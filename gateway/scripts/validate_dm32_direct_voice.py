#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Reproducible OFFLINE validation of the DM32 direct-voice path (Path A host side). SYNTHETIC audio, real Codec 2 and ffmpeg, no
serial port, no radio, no RF, no Telegram. Run from the repository root:

    python gateway/scripts/validate_dm32_direct_voice.py [--json out.json] [--pytest]

Prints one row per call length and mode: audio duration out vs in, measured loss, assembly and end-to-end latency, peak memory. With
``--pytest`` it then runs the three DM32 voice test files (receiver logic, serial-link simulation, transmit path)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for sub in ("gateway/vgw", "host/sdk/python", "sdr", "datavoice", "gateway", "gateway/tests/fixtures"):
    sys.path.insert(0, os.path.join(ROOT, sub))
os.environ.setdefault("M17LINK_LIB", os.path.join(ROOT, "build", "core", "libm17link.so"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--pytest", action="store_true")
    a = ap.parse_args()
    from dm32_voice_sim import measure

    from m17link_vgw.config import load
    from m17link_vgw.core.gateway import Gateway
    from vgw_fakes import FakeRadio
    d = tempfile.mkdtemp(prefix="dm32voice-")
    gw = Gateway(load(None, {"gateway": {"data_dir": d, "callsign": "GW1TST", "latitude": 31.9, "longitude": 35.0},
                             "voice": {"engine": "dv"}, "telegram": {"enabled": False}}), backend=FakeRadio())
    rows = []
    print(f"{'mode':>5} {'in s':>5} {'out s':>6} {'missing':>7} {'tail?':>5} {'asm ms':>7} {'e2e ms':>7} {'peak kB':>8}")
    for mode in (3200, 1600):
        for sec in (1, 5, 15, 30, 60):
            r = measure(sec, mode, gw)
            rows.append(r)
            print(f"{mode:>5} {sec:>5} {r['audio_s']:>6} {r['frames_missing']:>7} {str(r['tail_unknown']):>5} "
                  f"{r['assembly_ms']:>7} {r['voice_latency_ms']:>7} {r['assembly_peak_kb']:>8}")
    gw.db.close()
    bad = [r for r in rows if abs(r["audio_s"] - r["seconds"]) > 0.05 or r["frames_missing"] or r["tail_unknown"]]
    print("RESULT:", "FAIL " + str([(r["mode"], r["seconds"]) for r in bad]) if bad else "all complete calls: duration exact, no loss, tail known")
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rows, f, indent=1, default=str)
    rc = 1 if bad else 0
    if a.pytest:
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
        rc |= subprocess.call([sys.executable, "-m", "pytest", "-q", "-o", "addopts=-p no:cacheprovider",
                               "tests/unit/test_dm32_voice_rx.py", "tests/unit/test_dm32_voice_link.py",
                               "tests/unit/test_dm32_voice_tx.py"], cwd=os.path.join(ROOT, "gateway"), env=env)
    return rc


if __name__ == "__main__":
    sys.exit(main())
