#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The committed example report from synthetic recordings, the same bytes every time: python examples/make.py"""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from lrdlab import session as S, synth  # noqa: E402

SCENES = ["02-noise-capacitor", "04-carrier-short", "05-carrier-stops", "10-damaged", "11-pair"]
with tempfile.TemporaryDirectory() as t:
    d = synth.make(t, SCENES)
    rs = [S.analyse(d / n, d / f"{n}-sdr.wav" if "pair" in n else None) for n in SCENES]
    p = S.report(rs, HERE / "example-report-SYNTHETIC.html", wave_s=3.)
print(p, p.stat().st_size)
