# SPDX-License-Identifier: MIT
"""Phase times of the update engine for a full-size image, against the SIMULATED radio and a virtual clock.

    M17LINK_RF_TOOL=... python tests/fp31_updater/measure_timing.py

The clock adds 10 bit times per byte on the cable at 115200 baud, plus the simulator's ASSUMED erase and program time
per sector. It is an estimate of the cable, not a measurement of a radio. Human actions take no time here."""
import json
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (ROOT / "updater", ROOT / "host" / "sdk" / "python", pathlib.Path(__file__).parent):
    sys.path.insert(0, str(p))

from m17link_updater import sim            # noqa: E402
from world import World                    # noqa: E402

SIZE = 764152                              # the size of the FP3 RC1 application


def run(name, rf, kind="update", new="few"):
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, rf, size=SIZE, changed=5)
        st, _ = w.tool.modules()
        sha = w.sha2
        if new == "all":
            sha = w.store.add(*sim.artifact(sim.fixture_app(st, size=SIZE, seed=9), 3))
            w.store.authorize(sha, w.record["device_id"], sha[-8:])
        elif new == "unknown current":      # the radio runs an image this computer never stored: it is read and saved first
            other = sim.fixture_app(st, size=SIZE, seed=11)
            from m17link_updater import layout
            pm = w.radio.images["progmem"]
            w.radio.images["progmem"] = pm[:layout.APP_BASE] + layout.pad_app(other) + pm[layout.CODEC_SLOT:]
        elif new == "same":
            sha = w.sha1
        marks, engine = [], w.engine
        emit = engine.emit_cb

        def timed(type_, data):
            if not marks or marks[-1][0] != data["state"]:
                marks.append((data["state"], w.radio.clock.t))
            emit(type_, data)
        engine.emit_cb = timed
        start_v, start_h = w.radio.clock.t, time.perf_counter()
        job = w.run(kind, sha)
        out = {"scenario": name, "state": job.state, "sectors_written": (job.result or {}).get("sectors_written"),
               "virtual_s": round(w.radio.clock.t - start_v, 1), "host_s": round(time.perf_counter() - start_h, 2),
               "phases_s": {a: round(t1 - t0, 1) for (a, t0), (_, t1) in zip(marks, marks[1:]) if t1 - t0 >= 0.05}}
        print(json.dumps(out))


if __name__ == "__main__":
    rf = os.environ["M17LINK_RF_TOOL"]
    run("routine, 5 sectors changed", rf)
    run("routine, every sector changed", rf, new="all")
    run("same version again", rf, new="same")
    run("routine, current version unknown (saved first), every sector changed", rf, new="unknown current")
    run("identify", rf, kind="identify")
    run("data flash backup (first time, optional)", rf, kind="config_backup")
