# SPDX-License-Identifier: MIT
"""tools/fp31/validate.py: a candidate is a full SHA, and a run that did not show something is not a pass."""
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("fp31_validate", ROOT / "tools/fp31/validate.py")
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)
SHA = "a" * 40


def request(tmp_path, **k):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"schema": "fp31.validation", "version": 1, "candidate": SHA, "suites": ["gateway"], **k}))
    return p


@pytest.mark.parametrize("bad", [{"candidate": "develop"}, {"candidate": "60333a17"}, {"suites": []}, {"suites": ["flash"]}, {"minutes": 9999}, {"minutes": "30"},
                                 {"profiles": ["x; rm"]}, {"expect": {"m17link-fp3-full": "abc"}}, {"extra": 1}, {"version": 2}])
def test_a_bad_request_is_refused(tmp_path, bad):
    with pytest.raises(V.Bad):
        V.load_request(request(tmp_path, **bad))


def test_the_checkout_must_be_the_candidate_and_clean(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "f").write_text("1")
    git("add", "f")
    git("commit", "-q", "--no-gpg-sign", "-m", "one")
    head = V.git(tmp_path, "rev-parse", "HEAD")
    assert V.verify(tmp_path, head)["candidate"] == head
    for wrong in (SHA, head[:12], "HEAD"):
        with pytest.raises(V.Bad):
            V.verify(tmp_path, wrong)
    (tmp_path / "f").write_text("2")
    with pytest.raises(V.Bad, match="changes"):
        V.verify(tmp_path, head)


def test_not_checked_is_not_a_pass():
    assert V.judge([("a", True, 1)])["pass"] is True
    assert V.judge([("a", True, 1), ("b", None, None)])["pass"] is False
    assert V.judge([("a", False, 1)])["pass"] is False


def samples(mb_per_h, restart=None, n=180):
    return [{"t_s": 10 * i, "cpu_s": i if restart is None or i < restart else i - restart, "rss_mb": 100 + mb_per_h * i / 360} for i in range(n)]


def test_growth_is_measured_after_warm_up_and_not_across_a_restart():
    assert V.growth_per_h(samples(60)) == pytest.approx(60, rel=0.02)
    assert V.growth_per_h(samples(60, restart=90)) == pytest.approx(60, rel=0.05)
    assert V.growth_per_h(samples(60, n=20)) is None


def gateway(**k):
    return {"duration_s": 1800, "samples": samples(1), "ws": {"seq_gaps": 0}, "errors": [], "error_count": 0, "clean_exit_code": 0, "incoming_messages_stored": 9,
            "crash_recovery": {"restart_to_healthy_s": 2, "queued_before_kill": 5, "sent_automatically_after_restart": 0},
            "outgoing_states_at_end": {"ACKNOWLEDGED": 3}, "post_to_acknowledged_s": {"n": 3},
            "tx_budget_check": {"max_in_any_hour": 100, "max_airtime_s_in_any_hour": 100}, **k}


def test_a_replay_a_leak_or_a_missing_restart_is_not_a_pass():
    def ok(r):
        return V.judge(V.judge_gateway(r, 30))["pass"]
    assert ok(gateway())
    assert not ok(gateway(crash_recovery={"restart_to_healthy_s": 2, "queued_before_kill": 5, "sent_automatically_after_restart": 1}))
    assert not ok(gateway(crash_recovery={}))
    assert not ok(gateway(samples=samples(100)))
    assert not ok(gateway(outgoing_states_at_end={"QUEUED": 3}))
    assert not ok(gateway(duration_s=600))


def test_independent_builds_need_two_equal_records(tmp_path):
    def rec(name, sha, profile="p"):
        d = tmp_path / name
        d.mkdir()
        (d / f"image-{profile}-{name}.json").write_text(json.dumps({"profile": profile, "candidate": SHA, "sha256": sha, "size": 1}))
    assert not V.judge(V.compare(tmp_path))["pass"]
    rec("a", "1")
    assert not V.judge(V.compare(tmp_path))["pass"]
    rec("b", "1")
    assert V.judge(V.compare(tmp_path))["pass"]
    rec("c", "2")
    assert not V.judge(V.compare(tmp_path))["pass"]


TEMPORARY = {"fp31-validation.yml": "validation/fp31-*", "fp31-composite.yml": "validation/composite-*"}


def test_a_temporary_branch_starts_its_own_workflow_and_nothing_else():
    wf = ROOT / ".github/workflows"
    for name, pattern in TEMPORARY.items():
        on = (wf / name).read_text().split("\non:")[1].split("\npermissions:")[0]
        assert re.findall(r"^\s+(\w+):", on, re.M) == ["push", "branches"] and f'["{pattern}"]' in on
    for f in wf.glob("*.yml"):
        on = f.read_text().split("\non:")[1].split("\njobs:")[0]
        if f.name not in TEMPORARY and "\n  push:" in on:
            only = re.search(r"push:\n\s+branches: \[(.+?)\]", on)
            names = re.findall(r"[^\s,\"']+", only[1]) if only else []
            named = names and not any(n.startswith(("*", "validation")) for n in names)      # it lists its branches, none of them temporary
            assert "!validation/**" in on or named, f.name


@pytest.mark.parametrize("rc,ok", [(0, True), (-15, True), (-9, False), (-11, False), (1, False), (None, False)])
def test_only_an_ordinary_end_is_clean(rc, ok):
    assert V.clean_end(rc)[1] is ok


@pytest.mark.parametrize("script", ["package_windows.sh", "make_phase9_kit.sh"])
def test_a_package_with_the_diagnostics_has_their_lock(script):
    """m17kiss.py and tnc_status.py import port_lock.py from their own folder"""
    lines = (ROOT / "tools/scripts" / script).read_text(encoding="utf-8").splitlines()
    copied = [x for x in lines if x.startswith(("cp ", "for f in ")) and "m17kiss.py" in x]
    assert copied and all("port_lock.py" in x for x in copied)
