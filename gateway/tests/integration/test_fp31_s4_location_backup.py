# SPDX-License-Identifier: MIT
"""HOST. Database backups and coordinates (S8-22, contract C13)."""
from __future__ import annotations

import json
import sqlite3

import pytest
from m17link_vgw import locbackup
from m17link_vgw.cli import main
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.telegram.transport import MockTransport
from test_rc23_receive import FIELD, GW, d1, frame

LAT, LON = 32.0853, 34.7818


def stored(make_cfg, export=False):
    c = make_cfg("bk", gateway={"callsign": GW}, field={"station": FIELD},
                 location={"store_history": True, "sharing_enabled": True, "export_coordinates": export},
                 telemetry={"alerts_enabled": True, "distance_m": 1.0, "cooldown_s": 0},
                 telegram={"enabled": True, "mode": "mock", "allowed_users": [1001]})
    gw = Gateway(c, telegram_transport=MockTransport())
    raw = d1(3, LAT, LON)
    assert gw.rc23.ingest(frame(raw))["accepted"]
    gw.telegram.enqueue(5001, "location", json.dumps({"lat": LAT, "lon": LON}), ref=FIELD)
    gw.log("warning", "test", f"at {LAT}, {LON}", {"lat": LAT})
    return gw, c, raw


def holds(path, raw) -> list[str]:
    data = path.read_bytes()
    with sqlite3.connect(path) as db:
        points = db.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
    return [x for x, found in (("text", b"32.085" in data), ("raw", raw.hex().encode() in data), ("points", points > 0)) if found]


def test_a_backup_that_is_taken_away_holds_no_coordinate(make_cfg, tmp_path):
    gw, c, raw = stored(make_cfg)
    about = locbackup.write(c, gw.db, str(tmp_path / "out.sqlite3"))
    assert holds(tmp_path / "out.sqlite3", raw) == []
    assert about == {"contains_coordinates": False, "points_left_out": 1, "switches_on": ["store_history", "external_sharing"]}
    assert gw.db.scalar("SELECT COUNT(*) FROM positions") == 1                     # the database itself is untouched
    with pytest.raises(PermissionError):
        locbackup.write(c, gw.db, str(tmp_path / "asked.sqlite3"), include_positions=True)
    assert not (tmp_path / "asked.sqlite3").exists()
    gw.db.close()


@pytest.mark.parametrize("kw,export", [({"whole": True}, False), ({"include_positions": True}, True)])
def test_the_computers_own_copy_and_an_asked_export_are_whole(make_cfg, tmp_path, kw, export):
    gw, c, raw = stored(make_cfg, export)
    assert locbackup.write(c, gw.db, str(tmp_path / "out.sqlite3"), **kw)["contains_coordinates"] is True
    assert holds(tmp_path / "out.sqlite3", raw) == ["text", "raw", "points"]
    gw.db.close()


def test_the_command(make_cfg, tmp_path, monkeypatch, capsys):
    gw, c, raw = stored(make_cfg)
    gw.db.close()
    monkeypatch.setattr("m17link_vgw.cli.load", lambda *_a, **_k: c)
    assert main(["backup", "--config", "x", "--out", str(tmp_path / "a")]) == 0
    assert "contains_coordinates: false (1 stored points left out)" in capsys.readouterr().err
    assert main(["backup", "--config", "x", "--out", str(tmp_path / "b"), "--include-positions"]) == 2
    assert "location_export_off" in capsys.readouterr().err
    assert main(["backup", "--config", "x", "--out", str(tmp_path / "c"), "--whole-local"]) == 0
    assert holds(tmp_path / "c", raw) == ["text", "raw", "points"]


def test_every_script_that_keeps_a_copy_asks_for_the_whole_one():
    from pathlib import Path
    pi = Path(__file__).resolve().parents[2] / "deployment/raspberry-pi"
    for f in ("backup.sh", "uninstall.sh"):
        calls = [x for x in (pi / f).read_text().splitlines() if "-m m17link_vgw backup" in x]
        assert calls and all("$WHOLE" in x for x in calls), f
    callers = {p.name for p in pi.glob("*.sh") if "-m m17link_vgw backup --config" in p.read_text()}
    assert not callers - {"backup.sh", "uninstall.sh"}
