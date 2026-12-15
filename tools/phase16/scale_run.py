#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Location scale run (Phase 16H): 1, 10, 50, 100, 500 and 1000 synthetic stations through the real components.

For each station count N, every station sends --reports position reports (m17link.location.v1, synthetic callsigns
SCL0001.. and synthetic coordinates). They go, in this process, through:
  * the SDK encoder/decoder (VD location body -> decode -> location.v1 event), as the SDR decoder does;
  * the Station Map's validation + engine + SQLite store (as `replay --offline` does);
  * the Home Station's store (store.apply into its SQLite database) and its Station Directory query.
Measured: throughput of each stage, the directory query time at N stations, database sizes and the process's peak
RSS. A repeat of every report is sent once more to check that nothing is stored twice.

Development-machine numbers: NOT Raspberry Pi numbers.

  python tools/phase16/scale_run.py --out DIR [--counts 1 10 50 100 500 1000] [--reports 20]
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import shutil
import struct
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in ("host/sdk/python", "station_map", "home_station", "gateway", "sdr"):
    sys.path.insert(0, os.path.join(ROOT, p))

from m17link import location as L  # noqa: E402


def reports(n: int, k: int, t0: float) -> list[tuple[str, bytes, float, int]]:
    out = []
    for r in range(k):
        for i in range(n):
            lat = -30.0 + (i % 100) * 0.6 + r * 0.0001
            lon = -60.0 + (i // 100) * 0.9 + r * 0.0001
            # the 11-byte format v1 body, as m17l_vd_set_location writes it (lat, lon e7, altitude, flags)
            body = struct.pack(">iihB", int(round(lat * 1e7)), int(round(lon * 1e7)), 0, 0)
            out.append((f"SCL{i + 1:04d}", body, t0 + r * 30 + i * 0.001, r * 100000 + i))
    return out


def run(n: int, k: int, tmp: str) -> dict:
    from m17link_home import store as HS
    from m17link_home.db import Database as HDb
    from m17link_station_map import config as MC
    from m17link_station_map.engine import Engine
    from m17link_station_map.store import Store as MStore
    from m17link_station_map.validation import parse_json_event

    t_base = time.time() - k * 30 - 60
    reps = reports(n, k, t_base)
    # 1. decode (SDK, as the SDR decoder) and build location.v1 events
    t0 = time.perf_counter()
    events = []
    for cs, body, t, mid in reps:
        loc = L.decode_vd_location(body)
        events.append(L.vd_location_event(loc, callsign=cs, source="scale", received_time=t, message_id=mid,
                                          simulation=True))
    t_dec = time.perf_counter() - t0
    # 2. Station Map ingest
    cfg = MC.Config(data_dir=os.path.join(tmp, f"map{n}"))
    cfg.history.real_enabled = True
    cfg.allowed_sources = ["scale"]          # as an operator lists the receiver's [location] station_id
    ms = MStore(cfg.db_path)
    eng = Engine(cfg, ms, clock=lambda: time.time())
    eng.allow_simulation = True
    lines = [json.dumps(e) for e in events]
    t0 = time.perf_counter()
    for i in range(0, len(lines), 200):
        eng.ingest_many([parse_json_event(x) for x in lines[i:i + 200]], "scale")
    t_map = time.perf_counter() - t0
    pos1, dup1 = eng.counters["positions"], eng.counters["duplicates"]
    nrep = min(len(lines), 500)
    eng.ingest_many([parse_json_event(x) for x in lines[:nrep]], "scale")   # every one of these is a repeat
    map_dup_extra = eng.counters["positions"] - pos1                         # positions stored again: must be 0
    map_dups_seen = eng.counters["duplicates"] - dup1
    map_stations = len(eng.stations)
    ms.close()
    # 3. Home Station store + directory query
    hdb = HDb(os.path.join(tmp, f"home{n}", "home.sqlite3"))
    recs = [{"type": "location", "source": "sdr", "ext_id": f"{e['callsign']}-{e['event_id']}",
             "callsign": e["callsign"], "latitude": e["latitude"], "longitude": e["longitude"],
             "fix_valid": e["fix_valid"], "received_at": e["received_time_utc"], "event": e} for e in events]
    t0 = time.perf_counter()
    for i in range(0, len(recs), 200):
        with hdb.tx() as c:
            HS.apply(c, recs[i:i + 200])
    t_home = time.perf_counter() - t0
    with hdb.tx() as c:
        dup = HS.apply(c, recs[:min(len(recs), 500)])
    q0 = time.perf_counter()
    rows = hdb.query("SELECT * FROM stations ORDER BY favorite DESC, last_seen DESC NULLS LAST, callsign LIMIT 1000")
    t_q = (time.perf_counter() - q0) * 1000
    hist = hdb.query("SELECT COUNT(*) AS n FROM locations")[0]["n"]
    hdb.close()

    def size(d):
        return sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(d) for f in fs)
    return {"stations": n, "reports": len(reps), "decode_per_s": round(len(reps) / t_dec),
            "map_ingest_per_s": round(len(reps) / t_map), "map_stations": map_stations,
            "map_repeats_stored": map_dup_extra, "map_repeats_flagged": map_dups_seen, "repeats_sent": nrep, "home_ingest_per_s": round(len(reps) / t_home),
            "home_repeats_stored": len(dup["locations"]), "home_history_rows": hist,
            "home_directory_rows": len(rows), "home_directory_query_ms": round(t_q, 2),
            "map_db_bytes": size(os.path.join(tmp, f"map{n}")), "home_db_bytes": size(os.path.join(tmp, f"home{n}")),
            "peak_rss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--counts", nargs="*", type=int, default=[1, 10, 50, 100, 500, 1000])
    ap.add_argument("--reports", type=int, default=20)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="m17link-scale-")
    rows = []
    try:
        for n in a.counts:
            r = run(n, a.reports, tmp)
            rows.append(r)
            print(json.dumps(r), flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    res = {"what": "Phase 16 location scale run (synthetic, in-process)", "reports_per_station": a.reports,
           "machine": {"platform": platform.platform(), "python": platform.python_version(), "cpus": os.cpu_count(),
                       "note": "development machine: NOT Raspberry Pi numbers"}, "rows": rows}
    json.dump(res, open(os.path.join(a.out, "scale.json"), "w"), indent=1)
    md = [f"# Location scale run ({a.reports} reports per station, SYNTHETIC)", "",
          f"Machine: {res['machine']['platform']}, {res['machine']['cpus']} CPUs. **Not Raspberry Pi numbers.**", "",
          "| Stations | Reports | Decode /s | Map ingest /s | Map stations | Repeats sent | Map repeats flagged / stored | Home ingest /s | "
          "Home repeats stored | Directory query ms | Map DB KB | Home DB KB | Peak RSS MB |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['stations']} | {r['reports']} | {r['decode_per_s']} | {r['map_ingest_per_s']} | "
                  f"{r['map_stations']} | {r['repeats_sent']} | {r['map_repeats_flagged']} / {r['map_repeats_stored']} | "
                  f"{r['home_ingest_per_s']} | "
                  f"{r['home_repeats_stored']} | {r['home_directory_query_ms']} | {r['map_db_bytes'] // 1024} | "
                  f"{r['home_db_bytes'] // 1024} | {round(r['peak_rss_kb'] / 1024, 1)} |")
    open(os.path.join(a.out, "scale.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))
    bad = [r for r in rows if r["map_repeats_stored"] or r["map_repeats_flagged"] != r["repeats_sent"] or r["home_repeats_stored"] or
           r["home_directory_rows"] != r["stations"] or r["map_stations"] != r["stations"]]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
