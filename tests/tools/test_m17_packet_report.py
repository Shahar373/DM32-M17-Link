# SPDX-License-Identifier: MIT
"""tools/diagnostics/m17_packet_report.py: read only, explicit about missing values, one request per record."""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "diagnostics" / "m17_packet_report.py"
FIX = ROOT / "tests" / "fixtures" / "m17_csma"
sys.path.insert(0, str(TOOL.parent))
import m17_packet_report as r  # noqa: E402


def run(*args):
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True, timeout=60)


def test_busy_rssi_record_from_host_simulation(tmp_path):
    p = run("--from-file", str(FIX / "busy_rssi_host_sim.txt"), "--from-file", str(FIX / "m17link_identity_example.txt"),
            "--json", "--output", str(tmp_path / "out"))
    assert p.returncode == 0, p.stderr
    rec = json.loads(p.stdout)
    req = rec["request"]
    assert rec["available"] and rec["consistent"]
    assert req["serial"] == "14" and req["state"] == "done" and req["result"] == "busy"
    assert req["why"] == "rssi_above_line"
    assert req["conditions"]["RSSI above busy line"] == 143 and req["conditions"]["carrier flag"] == 0
    assert req["rssi_line"] == "-100" and req["rssi_min"] == "-78"
    assert rec["identity"]["own"] == "N0CALL-1"
    assert rec["transmitted"] is False and rec["configuration_written"] is False
    assert (tmp_path / "out" / "report.json").is_file() and (tmp_path / "out" / "report.md").is_file()


def test_summary_text():
    p = run("--from-file", str(FIX / "busy_rssi_host_sim.txt"))
    assert p.returncode == 0
    assert "Channel busy" in p.stdout and "RSSI above busy line" in p.stdout
    assert "uncalibrated" in p.stdout and "Nothing was transmitted" in p.stdout
    assert "Station: own=unavailable" in p.stdout or "Station: unavailable" in p.stdout


def test_old_firmware_without_section(tmp_path):
    f = tmp_path / "old.txt"
    f.write_text("m17link.built=1\nm17link.id.own=N0CALL\n", encoding="utf-8")
    p = run("--from-file", str(f), "--json")
    assert p.returncode == 1
    rec = json.loads(p.stdout)
    assert rec["available"] is False and "no m17_csma view section" in rec["note"]


def test_missing_values_are_explicit():
    rec = r.analyse({"m17_csma.built": "1", "m17_csma.consistent": "1", "m17_csma.state": "wait",
                     "m17_csma.serial": "3"}, {}, {})
    req = rec["request"]
    assert req["rssi_min"] == r.UNAVAILABLE and req["conditions"]["M17 lock"] == r.UNAVAILABLE
    assert req["attribution"] == "The request is still in progress."
    assert rec["identity"] == r.UNAVAILABLE


def test_no_request_since_power_on():
    rec = r.analyse({"m17_csma.built": "1", "m17_csma.consistent": "1", "m17_csma.state": "none"}, {}, {})
    assert "No M17 message request" in rec["note"]


def test_only_read_requests_allowed():
    for _, cmd in r.REQUESTS:
        assert cmd[0] in ("version", "view")
    assert r.allowed(["view", "--section", "m17_csma"])
    for bad in (["send", "x"], ["m17", "msg", "send"], ["setting", "x", "1"], ["view"], ["reset"]):
        assert not r.allowed(bad)


def test_bad_port_and_client():
    assert run("--port", "COM4; rm", "--client", "x").returncode == 2
    assert run("--port", "COM4", "--client", str(TOOL)).returncode == 2


def test_plan_sends_nothing():
    p = run("plan")
    assert p.returncode == 0 and "m17_csma" in p.stdout and "support" in p.stdout
