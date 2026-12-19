# SPDX-License-Identifier: MIT
"""deployment/raspberry-pi/run-endurance.sh with a STUB runner (HOST): detached start that outlives the starting shell,
progress and result files, refusal of a second run, an interrupted run keeping its evidence, never reusing a directory.
The real 12 h runner is NOT started here."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time

import pytest

SH = pathlib.Path(__file__).resolve().parents[2] / "deployment" / "raspberry-pi" / "run-endurance.sh"

STUB = '''
import argparse, json, sys, time
ap = argparse.ArgumentParser(); ap.add_argument("--hours"); ap.add_argument("--out"); ap.add_argument("--progress")
a = ap.parse_args(); mode = %r
for i in range(1, 5):
    json.dump({"t_s": i * 10.0, "of_s": 40.0, "checks_failed": [], "errors": 0, "sent": i, "rss_mb": 50.0,
               "phases": [{"t_s": 1, "what": "stub phase"}]}, open(a.progress, "w"))
    time.sleep(1.5)
if mode in ("finish", "finish_lingering"):
    json.dump({"hours": 0.01, "duration_s": 40.0, "checks": [{"check": "x", "result": "pass"}], "error_count": 0}, open(a.out, "w"))
    if mode == "finish_lingering":
        time.sleep(8)    # the process outlives its result (as the real runner does for a moment)
else:
    sys.exit(3)          # dies without a result
'''


def run(args, env, cwd):
    return subprocess.run(["sh", str(SH), *args], env=env, cwd=cwd, capture_output=True, text=True, timeout=60)


def env_for(tmp, mode):
    stub = tmp / f"stub_{mode}.py"
    stub.write_text(STUB % mode)
    return {**os.environ, "PYTHON": sys.executable, "M17_ENDURANCE_RUNNER": str(stub), "M17_EVIDENCE_BASE": str(tmp / "ev"),
            "PYTHONPATH": str(pathlib.Path(__file__).resolve().parents[2] / "vgw"), "M17_ENDURANCE_ALLOW_SHORT": "1"}


def wait(cond, t=15):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def test_detached_run_finishes_and_reports(tmp_path):
    env = env_for(tmp_path, "finish")
    r = run(["start", "--hours", "0.01"], env, tmp_path)
    assert r.returncode == 0, r.stderr
    d = next((tmp_path / "ev").glob("endurance-*"))
    assert (d / "meta.txt").read_text().count("SIMULATION") == 1 and (d / "pid").exists()
    r2 = run(["start"], env, tmp_path)                                   # a second run while one is alive is refused
    assert r2.returncode != 0 and "already in progress" in r2.stderr
    s = run(["status", str(d)], env, tmp_path)
    assert "RUNNING" in s.stdout, s.stdout
    assert wait(lambda: (d / "result.json").exists())
    assert wait(lambda: "FINISHED" in run(["status", str(d)], env, tmp_path).stdout)
    assert json.loads((d / "result.json").read_text())["duration_s"] == 40.0


def test_interrupted_run_keeps_evidence_and_says_so(tmp_path):
    env = env_for(tmp_path, "die")
    assert run(["start"], env, tmp_path).returncode == 0
    d = next((tmp_path / "ev").glob("endurance-*"))
    assert wait(lambda: not os.path.exists(f"/proc/{(d / 'pid').read_text().strip()}"), 20)
    s = run(["status", str(d)], env, tmp_path)
    assert "GONE" in s.stdout and "INTERRUPTED" in s.stdout, s.stdout
    note = (d / "INTERRUPTED.txt").read_text()
    assert "no result.json" in note and "completed duration" in note
    assert (d / "progress.json").exists() and (d / "run.log").exists()    # nothing deleted
    again = run(["start", "--dir", str(d)], env, tmp_path)                # never reuse a directory
    assert again.returncode != 0 and "never reused" in again.stderr


def test_a_missing_runner_is_an_error_not_a_silent_start(tmp_path):
    env = {**env_for(tmp_path, "finish"), "M17_ENDURANCE_RUNNER": str(tmp_path / "nope.py")}
    r = run(["start"], env, tmp_path)
    assert r.returncode != 0 and "runner not found" in r.stderr
    assert not (tmp_path / "ev").exists() or not list((tmp_path / "ev").glob("endurance-*"))


def test_a_run_shorter_than_the_scenario_can_honour_is_refused(tmp_path):
    env = {k: v for k, v in env_for(tmp_path, "finish").items() if k != "M17_ENDURANCE_ALLOW_SHORT"}
    for h in ("0.02", "0.2", "0"):
        r = run(["start", "--hours", h], env, tmp_path)
        assert r.returncode != 0 and "too short" in r.stderr
    assert not (tmp_path / "ev").exists() or not list((tmp_path / "ev").glob("endurance-*"))


def test_status_says_finished_when_the_result_exists_even_if_the_process_lingers(tmp_path):
    """Found by the installed-release smoke: the result file appears a moment before the process exits."""
    env = env_for(tmp_path, "finish_lingering")
    assert run(["start", "--hours", "0.01"], env, tmp_path).returncode == 0
    d = next((tmp_path / "ev").glob("endurance-*"))
    assert wait(lambda: (d / "result.json").exists())
    pid = int((d / "pid").read_text())
    os.kill(pid, 0)                                                      # still alive
    out = run(["status", str(d)], env, tmp_path).stdout
    assert "FINISHED" in out and "RUNNING" not in out, out
