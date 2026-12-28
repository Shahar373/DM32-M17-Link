# SPDX-License-Identifier: MIT
"""S1's capture format is this receiver's input format: same rate, same integers, gaps said"""
import importlib.util
from pathlib import Path

import numpy as np

import from_capture as F
from lrdlab import capture as CAP

q = importlib.util.spec_from_file_location("phase2_conftest", Path(__file__).resolve().parents[2] / "phase2" / "tests" / "conftest.py")
m = importlib.util.module_from_spec(q)
q.loader.exec_module(m)
s1 = m.s1                                              # S1's folder at the pinned commit, read only


def test_a_capture_is_decoded(tmp_path, s1):
    d, info = F.make(tmp_path / "burst", 26.)
    c = CAP.read(d)
    assert c.ok and c.label == "SYNTHETIC" and c.gaps
    e = F.listen(c)
    assert [q[1] for q in e] == ["a burst begins", "decoded"] and (e[1][3] == info).all()
    m, _ = s1
    assert not m.validate(d)                           # S1's own validator accepts what is written here


def test_s1_examples(s1):
    """Every valid example of S1 runs through the receiver; none holds a burst, none is taken for a message"""
    n = 0
    for p in sorted(s1[1].rglob("capture.json")):
        c = CAP.read(p.parent)
        if c.ok and c.rate == 8000:
            assert not any(q[3] is not None for q in F.listen(c))
            n += 1
    assert n >= 5


def test_wrong_rate_is_refused(tmp_path):
    d = CAP.write(tmp_path / "x", np.arange(-4000, 4000, dtype=np.int16), sample_rate_hz=48000)
    try:
        F.listen(CAP.read(d))
    except ValueError:
        return
    raise AssertionError
