#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 16H: where does memory growth come from? Software only, synthetic data, no hardware, no network.

For the Station Map engine and the Home Station store (the two applications that keep state per station), it runs
rounds of ingest in-process and records after each round:

  * RSS (from /proc) and RSS after glibc ``malloc_trim(0)``      -> allocator retention = RSS before - after trim
  * the traced Python heap (``tracemalloc``)                      -> live Python objects
  * the size of each in-memory cache it can see (stations, dedupe) -> bounded caches
  * the database file size                                         -> intentional database growth

Two workloads per component:

  steady   the same N stations report again every round (a station set that does not grow). Live memory should be
           flat after warm-up; anything that keeps growing here is a leak candidate.
  growing  N new stations every round. Growth proportional to the number of stations is the expected cost of
           remembering them (bounded by retention and the configured limits), not a leak.

    python tools/phase16/mem_growth.py --rounds 30 --stations 200 --out docs/phase16/data/perf
"""
from __future__ import annotations

import argparse
import ctypes
import gc
import json
import os
import platform
import shutil
import sys
import tempfile
import time
import tracemalloc

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in ("host/sdk/python", "station_map", "home_station"):
    sys.path.insert(0, os.path.join(ROOT, p))

from m17link import location as L  # noqa: E402

try:
    _libc = ctypes.CDLL("libc.so.6")
except OSError:  # not glibc (Windows, macOS, musl): no trim figure
    _libc = None


def rss_kb() -> int:
    try:
        with open("/proc/self/status") as f:
            for ln in f:
                if ln.startswith("VmRSS"):
                    return int(ln.split()[1])
    except OSError:
        pass
    return -1


def trimmed_rss_kb() -> int:
    gc.collect()
    if _libc is not None:
        _libc.malloc_trim(0)
    return rss_kb()


def dir_kb(d: str) -> int:
    return sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(d) for f in fs) // 1024


def events(prefix: str, n: int, rnd: int, t: float) -> list[dict]:
    out = []
    for i in range(n):
        loc = {"latitude": 31.0 + (i % 100) * 0.001 + rnd * 1e-5, "longitude": 34.5 + (i // 100) * 0.001,
               "altitude_m": None, "fix_time": None, "position_source": None, "fix_dimension": None, "version": 1}
        out.append(L.vd_location_event(loc, callsign=f"{prefix}{i:05d}", source="mem", received_time=t + i * 0.001,
                                       message_id=rnd * 100000 + i, simulation=True))
    return out


def sample(rnd: int, t0: float, extra: dict) -> dict:
    before = rss_kb()
    after = trimmed_rss_kb()
    cur, peak = tracemalloc.get_traced_memory()
    return {"round": rnd, "t_s": round(time.time() - t0, 2), "rss_kb": before, "rss_trimmed_kb": after,
            "allocator_retained_kb": max(0, before - after), "py_heap_kb": cur // 1024, "py_heap_peak_kb": peak // 1024,
            **extra}


def run_map(workload: str, n: int, rounds: int, tmp: str) -> list[dict]:
    from m17link_station_map import config as MC
    from m17link_station_map.engine import Engine
    from m17link_station_map.store import Store
    d = os.path.join(tmp, f"map-{workload}")
    cfg = MC.Config(data_dir=d)
    cfg.history.real_enabled = True
    cfg.allowed_sources = ["mem"]
    st = Store(cfg.db_path)
    eng = Engine(cfg, st, clock=time.time)
    eng.allow_simulation = True
    t0, base, rows = time.time(), time.time() - rounds * 60 - 600, []
    for r in range(rounds):
        prefix = "ST" if workload == "steady" else f"G{r:03d}"
        evs = events(prefix, n, r, base + r * 60)
        for i in range(0, len(evs), 200):
            eng.ingest_many(evs[i:i + 200], "mem")
        seen = getattr(eng, "_seen", None)
        rows.append(sample(r, t0, {"stations": len(eng.stations), "dedupe_cache": len(seen) if seen is not None else None,
                                   "db_kb": dir_kb(d), "positions": eng.counters["positions"]}))
    st.close()
    return rows


def run_home(workload: str, n: int, rounds: int, tmp: str) -> list[dict]:
    from m17link_home import store as HS
    from m17link_home.db import Database
    d = os.path.join(tmp, f"home-{workload}")
    db = Database(os.path.join(d, "home.sqlite3"))
    t0, base, rows = time.time(), time.time() - rounds * 60 - 600, []
    for r in range(rounds):
        prefix = "ST" if workload == "steady" else f"G{r:03d}"
        recs = [{"type": "location", "source": "sdr", "ext_id": e["event_id"], "callsign": e["callsign"],
                 "latitude": e["latitude"], "longitude": e["longitude"], "fix_valid": True,
                 "received_at": e["received_time_utc"], "event": e} for e in events(prefix, n, r, base + r * 60)]
        recs += [{"type": "message", "source": "sdr", "ext_id": f"m{r}-{i}", "session": "s", "receiver": "r",
                  "src": f"{prefix}{i:05d}", "dst": "@ALL", "can": 0, "text": f"round {r} message {i}", "format": "sms",
                  "label": "SYNTHETIC", "validation": "CRC valid", "received_at": recs[i]["received_at"],
                  "fwd_state": "not_configured"} for i in range(n)]
        for i in range(0, len(recs), 200):
            with db.tx() as c:
                HS.apply(c, recs[i:i + 200])
        rows.append(sample(r, t0, {"stations": db.scalar("SELECT COUNT(*) FROM stations"),
                                   "messages": db.scalar("SELECT COUNT(*) FROM messages"), "db_kb": dir_kb(d)}))
    db.close()
    return rows


def verdict(rows: list[dict], workload: str) -> dict:
    """Growth of live Python memory per round over the last quarter of the run (after warm-up and after the bounded
    caches have filled when the run is long enough)."""
    k = len(rows)
    a, b = rows[(3 * k) // 4], rows[-1]
    per = (b["py_heap_kb"] - a["py_heap_kb"]) / max(1, b["round"] - a["round"])
    rss_per = (b["rss_trimmed_kb"] - a["rss_trimmed_kb"]) / max(1, b["round"] - a["round"])
    return {"workload": workload, "py_heap_kb_per_round_after_warmup": round(per, 1),
            "rss_trimmed_kb_per_round_after_warmup": round(rss_per, 1),
            "allocator_retained_kb_last": b["allocator_retained_kb"], "db_kb_last": b["db_kb"]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rounds", type=int, default=30)
    ap.add_argument("--stations", type=int, default=200)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    tracemalloc.start(1)
    tmp = tempfile.mkdtemp(prefix="m17link-memgrowth-")
    res = {"what": "Phase 16H memory growth probe (synthetic, in-process)",
           "machine": {"platform": platform.platform(), "python": platform.python_version(), "cpus": os.cpu_count(),
                       "note": "development machine: NOT Raspberry Pi numbers"},
           "stations_per_round": a.stations, "rounds": a.rounds, "runs": {}}
    try:
        for comp, fn in (("station_map", run_map), ("home_station", run_home)):
            for w in ("steady", "growing"):
                rows = fn(w, a.stations, a.rounds, tmp)
                res["runs"][f"{comp}/{w}"] = {"rows": rows, "verdict": verdict(rows, w)}
                v = res["runs"][f"{comp}/{w}"]["verdict"]
                print(f"{comp:13} {w:8} heap {v['py_heap_kb_per_round_after_warmup']:+8.1f} KB/round, "
                      f"RSS(trimmed) {v['rss_trimmed_kb_per_round_after_warmup']:+8.1f} KB/round, "
                      f"allocator retained {v['allocator_retained_kb_last']} KB, DB {v['db_kb_last']} KB")
                gc.collect()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "mem_growth.json"), "w") as f:
            json.dump(res, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
