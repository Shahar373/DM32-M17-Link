#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Ingest throughput of the core (parse + validate + engine + SQLite WAL), in-process, no network.

    python tools/station_map/bench_ingest.py [--events 20000]

Uses the deterministic simulator's reports (500 stations), history enabled, a fresh temporary database.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "station_map"))

from m17link_station_map import config as cfgmod  # noqa: E402
from m17link_station_map.engine import Engine  # noqa: E402
from m17link_station_map.simulation.simulator import Simulator  # noqa: E402
from m17link_station_map.store import Store  # noqa: E402
from m17link_station_map.validation import parse_json_event  # noqa: E402


def events(n: int) -> list[str]:
    sim, out, t = Simulator("five-hundred", seed=3), [], 1_780_000_000.0
    while len(out) < n:
        out += [json.dumps(e) for e in sim.step(t)]
        t += 1.0
    return out[:n]


def run(batch: int, lines: list[str], tmp: Path) -> dict:
    cfg = cfgmod.Config(data_dir=str(tmp / f"b{batch}"))
    cfg.history.real_enabled = True
    store = Store(cfg.db_path)
    eng = Engine(cfg, store, clock=lambda: 1_780_000_000.0 + 86400)  # after every simulated receive time
    eng.allow_simulation = True
    per_batch = []
    t0 = time.perf_counter()
    for i in range(0, len(lines), batch):
        chunk = lines[i:i + batch]
        b0 = time.perf_counter()
        evs = [parse_json_event(x) for x in chunk]
        eng.ingest_many(evs, "bench")
        per_batch.append((time.perf_counter() - b0) * 1000)
    dt = time.perf_counter() - t0
    db = sum(p.stat().st_size for p in Path(cfg.data_dir).glob("station_map.sqlite*")) / 1e6
    res = {"batch": batch, "events": len(lines), "seconds": round(dt, 2), "events_per_s": round(len(lines) / dt),
           "batch_ms_median": round(statistics.median(per_batch), 2), "batch_ms_max": round(max(per_batch), 1),
           "accepted": eng.counters["accepted"], "positions": eng.counters["positions"],
           "stations": len(eng.stations), "db_mb": round(db, 2),
           "db_bytes_per_history_point": round(db * 1e6 / max(1, store.stats()["positions"]))}
    store.close()
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", type=int, default=20000)
    a = ap.parse_args()
    lines = events(a.events)
    with tempfile.TemporaryDirectory() as d:
        for b in (1, 25, 250):
            r = run(b, lines[: (4000 if b == 1 else len(lines))], Path(d))
            print(json.dumps(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
