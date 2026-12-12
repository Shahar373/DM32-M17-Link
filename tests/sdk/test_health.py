# SPDX-License-Identifier: MIT
"""Radio Health Monitor host side: unavailable values, CSV/JSONL logging, link-test report and replay."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "host", "sdk", "python"))

from m17link import health  # noqa: E402

VIEW = """m17link.built=1
health.firmware=abc123
health.uptime_s=42
health.battery_v=7.65
health.rssi_dbm=-
health.deadline_misses=3
apps.unread=2
lt.state=done
lt.sent=20
lt.echoes=18
lt.received=0
lt.lost=0
lt.per_ppm=0
lt.bits=0
lt.rtt_avg_ms=120
lt.voice_frames=0
lt.voice_lost=0
"""


def test_unavailable_is_none_never_zero():
    s = health.sample_from_view(health.parse_view_text(VIEW), "radio", 1.0)
    assert s.values["health.battery_v"] == 7.65
    assert s.values["health.rssi_dbm"] is None          # "-": not measured
    assert s.values["health.stack_min_free"] is None    # not sent at all
    assert s.values["health.deadline_misses"] == 3
    rows = dict(health.describe(s))
    assert rows["RSSI (dBm)"] == health.UNAVAILABLE


def test_csv_and_jsonl():
    c, j = io.StringIO(), io.StringIO()
    log = health.HealthLog(c, j)
    v = health.parse_view_text(VIEW)
    log.write(health.sample_from_view(v, "radio", 1.0))
    log.write(health.sample_from_view(v, "radio", 2.0))
    lines = c.getvalue().strip().splitlines()
    assert len(lines) == 3 and lines[0].startswith("time,source,health.firmware")
    hdr = lines[0].split(",")
    assert lines[1].split(",")[hdr.index("health.rssi_dbm")] == ""
    recs = list(health.read_jsonl(io.StringIO(j.getvalue())))
    assert recs[1]["time"] == 2.0 and recs[0]["health.rssi_dbm"] is None


def test_linktest_report():
    r = health.linktest_report(health.parse_view_text(VIEW), "replay")
    assert r["sent"] == 20 and r["echoes"] == 18
    assert abs(r["round_trip_loss"] - 0.1) < 1e-9
    assert r["per"] is None and r["ber"] is None and r["voice_continuity"] is None   # nothing received: unavailable
    assert r["rtt_avg_ms"] == 120 and r["ferr_hz"] is None
    assert "not RF measurements" in r["note"]


def test_replay_text_and_jsonl(tmp_path):
    p = tmp_path / "dump.txt"
    p.write_text(VIEW)
    assert health.replay(str(p))[0]["sent"] == 20
    q = tmp_path / "log.jsonl"
    v = health.parse_view_text(VIEW)
    q.write_text(json.dumps(v) + "\n" + json.dumps(v) + "\n")
    assert len(health.replay(str(q))) == 2
    out = io.StringIO()
    health.report_csv(health.replay(str(q)), out)
    assert out.getvalue().startswith("state,")


def test_cli_sim(tmp_path):
    c = tmp_path / "h.csv"
    assert health.main(["--sim", "--count", "2", "--interval", "0", "--csv", str(c), "--report", str(tmp_path / "r.json")]) == 0
    assert c.read_text().count("simulation") == 2
    assert json.loads((tmp_path / "r.json").read_text())[0]["source"] == "simulation"
