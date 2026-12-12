#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Studio GUI responsiveness under load (offscreen Qt, host CPU). SIMULATION: synthetic demo source and a simulated
link; no radio. Measures how long one GUI update (MainWindow.tick, which drains events and redraws views) takes
while the decoder runs flat out and the Communication tab moves a large file.

  ui_responsiveness.py [--seconds 60] [--json out.json]
"""
import argparse
import json
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from m17link_studio import app as APP  # noqa: E402
from m17link_studio import engine as E  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    APP.apply_theme(qapp, APP.DARK)
    w = APP.MainWindow()
    w.show()
    w.engine.start(E.DemoSource(realtime=False, bursts=None))     # decoder flat out, endless
    f = pathlib.Path(tempfile.mkdtemp()) / "big.bin"
    f.write_bytes(os.urandom(300_000))
    w.comm.send_file(str(f))
    ticks, t_end = [], time.monotonic() + a.seconds
    tabs = w.tabs.count()
    i = 0
    while time.monotonic() < t_end:
        if i % 50 == 0:
            w.tabs.setCurrentIndex((i // 50) % tabs)           # visit every tab while loaded
        t0 = time.perf_counter()
        qapp.processEvents()
        w.tick()
        ticks.append(time.perf_counter() - t0)
        i += 1
        time.sleep(0.1)                                           # the real timer period is 100 ms
    w.engine.stop()
    w.comm.close_link()
    ticks.sort()
    q = lambda p: round(1000 * ticks[min(len(ticks) - 1, int(p * len(ticks)))], 2)  # noqa: E731
    rep = {"label": "host CPU, offscreen Qt, SIMULATION load; not a hardware or Windows measurement",
           "seconds": a.seconds, "ticks": len(ticks), "tick_ms_p50": q(0.5), "tick_ms_p95": q(0.95),
           "tick_ms_p99": q(0.99), "tick_ms_max": q(1.0), "timeline_rows": w.timeline.rowCount(),
           "samples_processed": w.engine.samples, "events_dropped": w.engine.dropped_events,
           "budget_ms": 100, "pass": q(0.99) < 100}
    print(json.dumps(rep, indent=1))
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rep, indent=1))
    return 0 if rep["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
