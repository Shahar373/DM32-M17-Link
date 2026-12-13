# SPDX-License-Identifier: MIT
"""Phase 9.10: the fault campaign is a pure function of its seed and the code.

Session 1 reported two distributions for seed 20261213 (556 / 173 in commit cb52305's message, 558 / 171 in aec3eab's).
Re-running both commits' own trees gives 558 / 171 for both, and every commit since gives the same, with any
PYTHONHASHSEED and under CPU load. Earlier commits (before 8038f84's firmware-aligned simulator) give 523 / 206. The
556 / 173 numbers came from a working tree that was never committed, so the difference was a code change, not wall-clock
time, scheduling or shared state (docs/integration/REGRESSION_REPORT.md). These tests keep it that way: a run never
reads the wall clock for a decision, repeats exactly, and a change in its outcome is a deliberate, reviewed change."""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools/benchmark/fault_campaign.py"


def _campaign():
    spec = importlib.util.spec_from_file_location("fault_campaign", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _strip(r):
    r = dict(r)
    r.pop("real_s")
    return r


def test_same_seed_same_result_in_one_process():
    F = _campaign()
    assert _strip(F.run(n=64)) == _strip(F.run(n=64))


def test_wall_clock_does_not_steer_the_campaign(monkeypatch):
    """A wall clock that leaps forwards by up to 40 s at every read (as a loaded or suspended host might) must not change
    a single classification. It stays monotonic, as time.monotonic is: a backwards clock would only make the SDK's
    zero-timeout polls wait, which says nothing about the campaign."""
    F = _campaign()
    want = _strip(F.run(n=64))
    real = time.monotonic
    k = [0, 0.0]

    def leaping():
        k[0] += 1
        k[1] += (k[0] * 7919 % 41)          # 0..40 s more at each read, deterministic
        return real() + k[1]
    monkeypatch.setattr(time, "monotonic", leaping)
    monkeypatch.setattr(time, "time", leaping)
    got = F.run(n=64)
    assert _strip(got) == want


def test_hash_seed_does_not_change_the_result(tmp_path):
    out = []
    for hs in ("0", "4242"):
        j = tmp_path / f"c{hs}.json"
        env = dict(os.environ, PYTHONHASHSEED=hs)
        subprocess.run([sys.executable, str(SCRIPT), "--n", "64", "--json", str(j)], check=True, env=env,
                       stdout=subprocess.DEVNULL)
        out.append(_strip(json.loads(j.read_text())))
    assert out[0] == out[1]


def test_pinned_outcome_for_the_reference_seed():
    """If this fails, the SDK or the simulator changed how transfers end. That can be right, but it must be
    deliberate: regenerate docs/development/FAULT_CAMPAIGN.md (--n 1000) and update this pin in the same commit."""
    r = _campaign().run(n=64)
    assert r["classes"] == {"successful": 39, "rejected": 12, "detected_corrupt": 7, "undetected_corrupt": 0,
                            "timeout": 2, "cancelled": 4}
    assert r["violations"] == []
