#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measure what the lab costs ON THE MACHINE THIS RUNS ON: record ingestion, database growth, memory, view latency,
offline tile reads and (with sdr/ and numpy) SDR spectrum processing. SYNTHETIC data in a temporary directory.
Nothing here opens a radio or a receiver. A result from a desktop says nothing about a Raspberry Pi 5.

    python tools/station_map/lab_bench.py [--records 50000] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("gateway/vgw", "host/sdk/python", "station_map", "sdr"):
    sys.path.insert(0, str(ROOT / p))

from m17link.telemetry import labsynth                                 # noqa: E402
from m17link.telemetry import measure as M                             # noqa: E402
from m17link_vgw.lab import LabService, LabStore                       # noqa: E402


def rss_mb() -> float:
    """Peak resident memory of this process so far."""
    v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(v / (1024 if sys.platform != "darwin" else 1024 * 1024), 1)


def timed(fn):
    w, c = time.perf_counter(), time.process_time()
    out = fn()
    return out, {"wall_s": round(time.perf_counter() - w, 3), "cpu_s": round(time.process_time() - c, 3)}


def records(n: int) -> list:
    base = labsynth.experiment(1, experiment_id="b")
    out = []
    span = max(r.utc for r in base) - min(r.utc for r in base) + 60
    k = 0
    while len(out) < n:
        for r in base:
            d = r.to_dict()
            d["event_id"], d["utc"] = f"{k}:{r.event_id}", r.utc + k * span
            out.append(M.from_dict(d))
        k += 1
    return out[:n]


def poll(svc: LabService, seconds: float = 60.0, every: float = 3.0) -> dict:
    """The workload of an open lab page: every ``every`` s it asks for summary, map and events of the whole experiment,
    while a second client asks for the experiment list every 0.1 s. Served by uvicorn on 127.0.0.1."""
    import socket
    import threading
    import urllib.request
    import uvicorn
    from fastapi import FastAPI
    from m17link_vgw.api.routers import lab as lab_routes
    app = FastAPI()
    who = {"name": "bench", "role": "admin"}
    app.include_router(lab_routes.create_router(svc, viewer=lambda: who, admin=lambda: who))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    base = f"http://127.0.0.1:{port}/api/v1/lab/experiments"
    ms: dict = {"page": [], "list": []}
    errors = [0]
    end = time.monotonic() + seconds

    def get(url, into):
        t = time.perf_counter()
        try:
            urllib.request.urlopen(url, timeout=60).read()
            into.append((time.perf_counter() - t) * 1000)
        except OSError:
            errors[0] += 1

    def page():
        while time.monotonic() < end:
            start = time.monotonic()
            for view in ("summary", "map", "events"):
                get(f"{base}/b/{view}", ms["page"])
            time.sleep(max(0.0, every - (time.monotonic() - start)))

    t = threading.Thread(target=page)
    t.start()
    while time.monotonic() < end:
        get(base, ms["list"])
        time.sleep(0.1)
    t.join()
    server.should_exit = True

    def stats(v):
        v = sorted(v)
        return {"requests": len(v), **{f"p{q}_ms": round(v[min(len(v) - 1, int(q / 100 * len(v)))], 1)
                                       for q in (50, 95, 99)}} if v else {"requests": 0}
    return {"seconds": seconds, "every_s": every, "errors": errors[0], "page_views": stats(ms["page"]),
            "list_while_polling": stats(ms["list"])}


def run(n: int, tmp: Path) -> dict:
    res = {"machine": {"system": platform.system(), "arch": platform.machine(), "python": platform.python_version(),
                       "cpus": os.cpu_count()}, "records": n, "note": "this machine only; not a Raspberry Pi result"
           if "aarch64" not in platform.machine() else "check the model before calling this a Pi 5 result"}
    res["rss_start_mb"] = rss_mb()
    rs = records(n)
    res["rss_records_mb"] = rss_mb()
    store = LabStore(tmp / "lab.sqlite3", max_records=n, max_bytes=1 << 40, min_free_bytes=0)
    store.create("b", 0, {"category": "SYNTHETIC", "speed_profile": "urban"})
    _, t = timed(lambda: [store.add(rs[i:i + 1000]) for i in range(0, n, 1000)])
    res["ingest_batched"] = {**t, "records_per_s": round(n / t["wall_s"])}
    one = records(2000)
    store.create("s", 0, {})
    single = [M.from_dict({**r.to_dict(), "experiment_id": "s"}) for r in one]
    _, t = timed(lambda: [store.add([r]) for r in single])                       # how the live recorder writes
    res["ingest_one_by_one"] = {**t, "records_per_s": round(len(single) / t["wall_s"])}
    res["db_bytes_per_record"] = round(store.used_bytes() / (n + len(single)))
    res["db_used_mb"] = round(store.used_bytes() / 1048576, 1)
    del rs, single
    svc = LabService(store)
    res["views"] = {}
    for name, fn in (("summary", lambda: svc.summary("b")), ("map", lambda: svc.map("b")),
                     ("series", lambda: svc.series("b", "frame_loss")), ("events", lambda: svc.events("b")),
                     ("report", lambda: svc.report("b"))):
        out, t = timed(fn)
        res["views"][name] = {**t, "response_kb": round(len(json.dumps(out, default=str)) / 1024, 1)}
    res["rss_after_views_mb"] = rss_mb()
    res["polling"] = poll(svc)
    res["rss_peak_mb"] = rss_mb()
    from m17link_station_map.mbtiles import open_source
    import m17link_station_map
    src = open_source(Path(m17link_station_map.__file__).parent / "data" / "demo-natural-earth.mbtiles")
    _, t = timed(lambda: [src.tile(6, 38 + i % 3, 25 + i % 3) for i in range(5000)])
    res["tile_reads_5000"] = t
    src.close()
    try:
        from m17link_sdr.provider import SyntheticProvider
        p = SyntheticProvider()
        p.start("bench")
        got, t = timed(lambda: list(p.samples()))
        res["sdr_synthetic"] = {**t, "samples_out": len(got), "note": "synthetic source; not RSP1B throughput"}
    except Exception as e:  # noqa: BLE001 - the SDR is optional
        res["sdr_synthetic"] = {"unavailable": str(e)[:200]}
    store.close()
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", type=int, default=50_000)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as d:
        res = run(a.records, Path(d))
    text = json.dumps(res, indent=2)
    print(text)
    if a.json:
        a.json.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
