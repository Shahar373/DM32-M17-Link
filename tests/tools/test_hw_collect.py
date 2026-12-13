# SPDX-License-Identifier: MIT
"""tools/diagnostics/hw_collect.py against a fake debug client (SIMULATION): the requests it sends are exactly the
read-only allowlist, bad input stops it before anything runs, and the A vs B comparison reads the bench files."""
import importlib.util
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("hw_collect", ROOT / "tools/diagnostics/hw_collect.py")
hc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hc)

FAKE = r'''
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")
cmd = args[2:]
if cmd == ["m17", "bench"]:
    print("c2.c1600_dec_us=%s" % os.environ.get("FAKE_DEC", "5000"))
    print("c2.c1600_dec_crc=0xDF13A4AB")
elif cmd[:1] == ["view"]:
    print("health.stack_free.audio=1620")
else:
    print("ok")
'''


def fake_client(tmp_path, monkeypatch, dec="5000"):
    d = tmp_path / "rf"
    d.mkdir(exist_ok=True)
    c = d / "rfoundry_debug.py"
    c.write_text(FAKE)
    log = tmp_path / "requests.log"
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_DEC", dec)
    return c, log


def test_plan_is_read_only_allowlist():
    steps = hc.plan(5, 10)
    assert sum(1 for _, c, _ in steps if c == ["m17", "bench"]) == 5
    for _, cmd, _ in steps:
        assert hc.allowed(cmd) and not (hc.FORBIDDEN_WORDS & set(cmd))
    for bad in (["ptt"], ["radio", "tx"], ["reset"], ["reboot"], ["mem", "write"], ["view", "--section", "core", "x"],
                ["view", "--section", "storage"], ["tasks", "cpu", "--window", "100"], ["--dangerous", "version"]):
        assert not hc.allowed(bad)


def test_collect_sends_only_allowed_requests(tmp_path, monkeypatch):
    client, log = fake_client(tmp_path, monkeypatch)
    out = tmp_path / "A"
    rc = hc.main(["collect", "--port", "COM4", "--client", str(client), "--label", "A", "--reps", "3",
                  "--interval", "0", "--sha256", "ab" * 32, "--out", str(out)])
    assert rc == 0
    sent = [json.loads(l) for l in log.read_text().splitlines()]
    assert len(sent) == len(hc.plan(3, 0))
    for args in sent:
        assert args[:2] == ["--port", "COM4"] and hc.allowed(args[2:])
    m = json.loads((out / "collect.json").read_text())
    assert m["failed_requests"] == 0 and m["image_sha256"] == "ab" * 32 and len(m["requests"]) == len(sent)
    assert "c2.c1600_dec_us | 3 | 5000.000" in (out / "stats.md").read_text()
    assert (out / "summary.md").exists()


def test_bad_input_runs_nothing(tmp_path, monkeypatch):
    client, log = fake_client(tmp_path, monkeypatch)
    base = ["collect", "--client", str(client), "--label", "A", "--interval", "0", "--out", str(tmp_path / "x")]
    for extra in (["--port", "COM4; del"], ["--port", "LPT1"], ["--port", "COM4", "--reps", "0"],
                  ["--port", "COM4", "--sha256", "xyz"], ["--port", "COM4", "--label", "../A"]):
        args = base + extra
        if "--label" in extra:
            args = [a for a in base if a not in ("--label", "A")] + extra
        assert hc.main(args) == 2
    assert hc.main(["collect", "--port", "COM4", "--client", str(tmp_path / "other.py"), "--label", "A"]) == 2
    assert not log.exists()


def test_compare_a_vs_b(tmp_path, monkeypatch, capsys):
    for label, dec in (("A", "5000"), ("B", "4500")):
        client, _ = fake_client(tmp_path, monkeypatch, dec)
        assert hc.main(["collect", "--port", "COM4", "--client", str(client), "--label", label, "--reps", "2",
                        "--interval", "0", "--out", str(tmp_path / label)]) == 0
    capsys.readouterr()
    assert hc.main(["compare", str(tmp_path / "A"), str(tmp_path / "B"), "-o", str(tmp_path / "ab.md")]) == 0
    text = (tmp_path / "ab.md").read_text()
    assert "| c2.c1600_dec_us | 5000.000 | 4500.000 | -500.000 | -10.0 |" in text
    assert hc.main(["compare", str(tmp_path), str(tmp_path / "B")]) == 2
