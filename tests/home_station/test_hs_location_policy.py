# SPDX-License-Identifier: MIT
"""S8-22: the four location switches in the Home Station (docs/fp31/LOCATION_POLICY.md). HOST; synthetic stations and coordinates."""
import itertools
import json
import os
import re
import sqlite3
import tarfile
import types

import pytest
from fastapi.testclient import TestClient
from m17link.location_policy import FILE, USES, LocationPolicy, save
from m17link_home import backup, cli, positions, store
from m17link_home.db import utc_before
from m17link_home.station import HomeStation
from m17link_home.web.app import create_app

from .conftest import Session, make_cfg

LAT, LON = 31.951234, 35.054321
SEEN = ("31.951234", "35.054321")
NEAR = re.compile(rb"(?<!\d{8})(?<!\d\d:\d\d:)(?:31\.95|35\.05)")      # and not the seconds of a time
V1 = {"latitude": LAT, "longitude": LON, "fix_valid": True, "fix_time_utc": None}


def report(s, call="SIM8", n=1, t=None):
    s.ev("LOCATION", loc_id=f"L{n}", src=call, protocol="vd", latitude=LAT, longitude=LON, position_source="gps", location_v1=V1,
         **({"t": t} if t else {}))


def switches(cfg, **on):
    os.makedirs(cfg.station.data_dir, exist_ok=True)
    save(cfg.station.data_dir, LocationPolicy(**on))


def open_station(cfg):
    return HomeStation(cfg, start=False)


def close(hs):
    hs.sup.stop()
    hs.db.close()


def client(hs, role="viewer"):
    tok, _ = hs.tokens.create(f"t-{role}", role, created_by="test")
    return TestClient(create_app(hs), base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {tok}"})


def on_disk(folder):
    """Every file under the folder in which the coordinate can be found, as text or as the double SQLite stores."""
    import struct
    needles = [x.encode() for x in SEEN] + [struct.pack(">d", LAT), struct.pack(">d", LON)]
    return [p for d, _, fs in os.walk(folder) for p in (os.path.join(d, f) for f in fs)
            if any(n in open(p, "rb").read() for n in needles)]


def held(s, gate_cfg):
    """A session log behind the gate, as the worker and the simulator have it."""
    g = positions.Gate(gate_cfg)
    g.wrap(s.log)
    return g


@pytest.fixture
def cfg(tmp_path):
    return make_cfg(tmp_path)


def old_station(cfg, days=400, n=3):
    """A database as candidate 2 left it: positions stored without a question, no switches."""
    hs = open_station(cfg)
    with hs.db.tx() as c:
        store.apply(c, [{"type": "location", "source": "sdr", "ext_id": f"old{i}", "callsign": "SIMOLD", "latitude": LAT, "longitude": LON,
                         "fix_valid": True, "position_source": "gps", "received_at": utc_before((days - i) * 86400), "event": V1} for i in range(n)])
        c.execute("DELETE FROM settings WHERE key LIKE 'location.%'")
    close(hs)


def test_fresh_installation_live_only(cfg, tmp_path):
    s = Session(cfg.receiver.sessions_dir)
    g = held(s, cfg)
    hs = open_station(cfg)
    hs.adapter.live = lambda: g.live
    switches(cfg)                                                   # display on, the other three off
    report(s)
    hs.ingest_once()
    st = {x["callsign"]: x for x in hs.stations()}
    assert (st["SIM8"]["location"]["latitude"], st["SIM8"]["location"]["longitude"]) == (LAT, LON)
    (h,) = hs.location_history("SIM8")                              # that a report came is kept, and it is not "no fix"
    assert h["latitude"] is None and h["position_withheld"] is True
    assert on_disk(tmp_path) == []
    close(hs)
    assert on_disk(tmp_path) == []
    hs = open_station(cfg)
    while hs.ingest_once():
        pass
    assert {x["callsign"]: x["location"] for x in hs.stations()}["SIM8"] is None      # gone, not invented
    close(hs)


def test_the_search_sees_a_stored_position(cfg, tmp_path):
    switches(cfg, store_history=True)
    s = Session(cfg.receiver.sessions_dir)
    held(s, cfg)
    report(s)
    hs = open_station(cfg)
    hs.ingest_once()
    hs.db.checkpoint()
    assert len(on_disk(tmp_path)) == 2                              # the session log and the database
    close(hs)


def test_an_old_log_line_is_not_stored_when_storing_is_off(cfg, tmp_path):
    """The receiver wrote it with the switch on, or is an older program; the station's database still keeps nothing."""
    s = Session(cfg.receiver.sessions_dir)
    hs = open_station(cfg)
    report(s)
    hs.ingest_once()
    assert hs.db.scalar("SELECT COUNT(*) FROM locations WHERE latitude IS NOT NULL OR event LIKE '%31.95%'") == 0
    assert hs.db.scalar("SELECT loc_lat FROM stations WHERE callsign = 'SIM8'") is None
    close(hs)


def test_worker_passes_a_position_only_through_memory(cfg, tmp_path, monkeypatch):
    os.makedirs(cfg.run_dir(), exist_ok=True)
    s = Session(cfg.receiver.sessions_dir)
    g = held(s, cfg)
    report(s)
    monkeypatch.setattr(positions, "in_memory", lambda p: False)
    assert "live_locations" not in g.for_heartbeat() and "not in memory" in g.for_heartbeat()["live_locations_refused"]
    monkeypatch.setattr(positions, "in_memory", lambda p: True)
    hb = {"written": 0, "worker": {}, "receiver": {}, **g.for_heartbeat()}
    with open(cfg.status_file(), "w") as f:
        json.dump(hb, f)
    switches(cfg)
    hs = open_station(cfg)
    hs.ingest_once()
    assert {x["callsign"]: x["location"]["latitude"] for x in hs.stations()} == {"SIM8": LAT}
    assert "live_locations" not in json.dumps(hs.diagnostics()) and SEEN[0] not in json.dumps(hs.diagnostics())
    close(hs)


def test_the_real_decoder_behind_the_gate(cfg, tmp_path):
    """Synthetic IQ, the SDR receiver's decoder and session log, all three position formats: nothing of them on disk."""
    from m17link_sdr import config as SC
    from m17link_sdr.runner import ReceiverRun, make_source
    c = SC.Config()
    c.receiver.source, c.filters.allowed_sources, c.location.station_id, c.location.format_b = "synthetic", ["SIM1"], "t", True
    items = [{"kind": "location", "text": f"{LAT},{LON}", "src": "SIM1", "msg_id": 1}, {"kind": "location", "text": f"{LAT},{LON};src=fixed", "src": "SIM1", "msg_id": 2},
             {"kind": "meta_gnss", "text": f"{LAT},{LON}|hello", "src": "SIM1"}]
    run = ReceiverRun(c, make_source(c, items=items, realtime=False), None, log_root=cfg.receiver.sessions_dir)
    run.open()
    g = positions.Gate(cfg)
    g.wrap(run.log)
    run.run(seconds=30)
    assert len(g.live) == 3 and all(abs(x["latitude"] - LAT) < 1e-3 for x in g.live)
    found = [(f, w) for f in on_disk_near(tmp_path) for w in [open(f, "rb").read()]]
    assert found == []


def on_disk_near(folder):
    """As on_disk, for coordinates that a coarser format has rounded, and for the packet's own bytes."""
    return [p for d, _, fs in os.walk(folder) for p in (os.path.join(d, f) for f in fs) if NEAR.search(open(p, "rb").read())]


def test_what_counts_as_memory(tmp_path):
    m = tmp_path / "mounts"
    m.write_text("/dev/root / ext4 rw 0 0\ntmpfs /run tmpfs rw 0 0\n/dev/sdb /run/disk ext4 rw 0 0\ntmpfs /a\\040b tmpfs rw 0 0\n")
    assert [positions.in_memory(p, str(m)) for p in ("/run", "/run/m17link", "/run/disk/x", "/runner", "/var", "/a b/c")] == \
        [True, True, False, False, False, True]
    assert not positions.in_memory("/run", str(tmp_path / "missing"))


def test_upgrade_deletes_nothing(cfg):
    old_station(cfg)
    cfg.retention.max_messages = 1                                  # neither age nor number may take an old one
    count = "SELECT COUNT(*) FROM locations WHERE latitude IS NOT NULL"
    for combo in [None, *itertools.product((True, False), repeat=4)]:
        if combo:
            save(cfg.station.data_dir, LocationPolicy(*combo))
        hs = open_station(cfg)
        assert combo or (hs.location_policy == LocationPolicy(local_display=False) and hs.location_state()["notice"] is True)
        hs.retention_once()
        assert hs.db.scalar(count) == 3 and len(hs.location_history("SIMOLD")) == 3
        assert hs.location_state()["stored_points"] == 3
        close(hs)


def test_an_unread_log_from_before_is_an_old_record(cfg):
    s = Session(cfg.receiver.sessions_dir)
    report(s, n=1)
    old_station(cfg)
    hs = open_station(cfg)
    assert hs.db.scalar("SELECT COUNT(*) FROM locations WHERE callsign = 'SIM8'") == 0
    hs.ingest_once()
    assert [h["latitude"] for h in hs.location_history("SIM8")] == [LAT]
    report(s, n=2, t=hs.adapter.last_poll + 5)
    hs.ingest_once()
    assert [h["latitude"] for h in hs.location_history("SIM8")] == [None, LAT]
    close(hs)


def test_what_was_stored_with_consent_follows_the_retention(cfg):
    old_station(cfg)
    hs = open_station(cfg)
    hs.set_location_switch("store_history", True, "test")
    hs.locations_since = utc_before(300 * 86400)                    # as if the switch had been on for 300 days
    with hs.db.tx() as c:
        store.apply(c, [{"type": "location", "source": "sdr", "ext_id": "n", "callsign": "SIMNEW", "latitude": 1.0, "longitude": 2.0,
                         "received_at": utc_before(200 * 86400)}])
    cfg.retention.messages_days = 100
    hs.retention_once()
    assert not hs.location_history("SIMNEW") and len(hs.location_history("SIMOLD")) == 3
    close(hs)


ROUTES = ["/api/v1/overview", "/api/v1/stations", "/api/v1/stations/SIMOLD/locations", "/api/v1/stations-export", "/api/v1/receiver", "/api/v1/telegram",
          "/api/v1/system", "/api/v1/events", "/api/v1/diagnostics", "/api/v1/settings", "/api/v1/location-policy", "/api/v1/backups", "/api/v1/messages"]


@pytest.mark.parametrize("combo", list(itertools.product((True, False), repeat=4)))
def test_every_answer_in_every_combination(cfg, combo):
    old_station(cfg)
    p = LocationPolicy(*combo)
    save(cfg.station.data_dir, p)
    hs = open_station(cfg)
    c = client(hs, "admin")
    shows = set()
    for r in ROUTES:
        a = c.get(r)
        assert a.status_code == 200, (r, a.text)
        if any(x in a.text for x in SEEN):
            shows.add(r)
    assert shows == ({"/api/v1/stations", "/api/v1/stations/SIMOLD/locations"} if p.local_display else set())
    st = c.get("/api/v1/stations").json()
    loc = st["items"][0]["location"]
    assert st["location"]["enabled"] is p.local_display and "latitude" in loc
    assert loc.get("position_withheld", False) is (not p.local_display)     # never "no position"
    answer = c.patch("/api/v1/stations/SIMOLD", json={"notes": "n"})           # the answer to a change is a view too (S8-65)
    assert answer.status_code == 200 and answer.json()["notes"] == "n" and answer.json()["location"] == loc | {"age_s": answer.json()["location"]["age_s"]}
    assert any(x in answer.text for x in SEEN) is p.local_display and "loc_lat" not in answer.text
    plain = c.get("/api/v1/stations-export").json()
    assert plain["positions_withheld"] == 1 and "location" not in plain["stations"][0]
    x = c.get("/api/v1/stations-export?include_locations=true")
    if p.export_coordinates:
        assert x.json()["stations"][0]["location"]["latitude"] == LAT       # also when the pages show none: independent
    else:
        assert x.status_code == 409 and x.json()["error"]["code"] == "location_export_off" and SEEN[0] not in x.text
    c.close()
    close(hs)


def test_switching_needs_a_person(cfg):
    hs = open_station(cfg)
    v, a = client(hs), client(hs, "admin")
    url = "/api/v1/location-policy"
    assert v.post(url, json={"switch": "store_history", "on": True, "confirm": True}).status_code == 403
    for k in USES[1:]:
        assert a.post(url, json={"switch": k, "on": True}).status_code == 409
    for bad in ({"switch": "all", "on": True}, {"switch": "store_history", "on": 1, "confirm": True}, {"switch": "store_history", "on": True, "confirm": "yes"}):
        assert a.post(url, json=bad).status_code == 422
    assert hs.location_policy == LocationPolicy(local_display=False) and not os.path.exists(os.path.join(cfg.station.data_dir, FILE))
    before = hs.location_policy.to_dict()
    r = a.post(url, json={"switch": "store_history", "on": True, "confirm": True}).json()
    assert {k: r[k] for k in USES} == {**{k: before[k] for k in USES}, "store_history": True}
    row = hs.db.query("SELECT * FROM audit WHERE action = 'location.switch'")
    assert [(x["actor"], x["target"], json.loads(x["data"])) for x in row] == [("api:t-admin", "store_history", {"on": True})]
    close(hs)
    hs = open_station(cfg)
    assert hs.location_policy.store_history                          # survives a restart
    close(hs)


def test_a_switch_that_cannot_be_kept_did_not_change(cfg, monkeypatch):
    hs = open_station(cfg)
    a = client(hs, "admin")
    monkeypatch.setattr("os.replace", lambda *x: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    r = a.post("/api/v1/location-policy", json={"switch": "store_history", "on": True, "confirm": True})
    assert r.status_code == 507 and not hs.location_policy.store_history
    assert hs.db.scalar("SELECT COUNT(*) FROM audit WHERE action = 'location.switch'") == 0
    monkeypatch.undo()
    close(hs)


def run_backup(cfg, monkeypatch, **kw):
    monkeypatch.setattr(cli, "_load", lambda a: cfg)
    return cli.cmd_backup(types.SimpleNamespace(**{"dir": None, "tag": None, "no_rotate": False, "include_locations": False, "whole_local": False, **kw}))


def test_backups(cfg, tmp_path, monkeypatch, capsys):
    old_station(cfg)
    away = str(tmp_path / "usb")
    assert run_backup(cfg, monkeypatch) == 0 and json.loads(capsys.readouterr().out)["contains_coordinates"] is True      # its own folder: whole
    assert run_backup(cfg, monkeypatch, dir=away) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["contains_coordinates"] is False and out["positions_withheld"] == 3
    f = os.path.join(away, out["file"])
    into = tmp_path / "look"
    into.mkdir()
    with tarfile.open(f) as t:
        t.extractall(into, filter="data")
    assert on_disk(into) == []
    m = backup.verify(f)
    assert m["ok"] and m["counts"]["stations"] == 1 and m["contains_coordinates"] is False
    c = sqlite3.connect(into / "home.sqlite3")
    assert c.execute("SELECT COUNT(*) FROM locations").fetchone()[0] == 3
    c.close()
    assert run_backup(cfg, monkeypatch, dir=away, include_locations=True) == 1                                           # asked, but switched off
    assert "location_export_off" in capsys.readouterr().err and len(os.listdir(away)) == 1
    switches(cfg, export_coordinates=True)
    assert run_backup(cfg, monkeypatch, dir=away) == 0 and json.loads(capsys.readouterr().out)["contains_coordinates"] is False   # switched on, not asked
    assert run_backup(cfg, monkeypatch, dir=away, include_locations=True) == 0 and json.loads(capsys.readouterr().out)["contains_coordinates"] is True
    switches(cfg)
    assert run_backup(cfg, monkeypatch, dir=away, whole_local=True) == 0 and json.loads(capsys.readouterr().out)["contains_coordinates"] is True
    hs = open_station(cfg)
    assert hs.db.scalar("SELECT COUNT(*) FROM locations WHERE latitude IS NOT NULL") == 3                                 # the station's own data: untouched
    close(hs)


def test_a_restore_switches_nothing_on(cfg, tmp_path):
    old_station(cfg)
    switches(cfg, store_history=True, external_sharing=True, export_coordinates=True)
    hs = open_station(cfg)
    f = backup.create(hs.db, cfg, str(tmp_path / "b"))["path"]
    close(hs)
    new = make_cfg(tmp_path / "other")
    os.makedirs(new.station.data_dir)
    r = backup.restore(f, new.db_path())
    assert r["were_on_in_the_backup"] == list(USES[1:]) and r["contains_coordinates"] is True
    hs = open_station(new)
    assert not any(hs.location_policy.allows(u) for u in USES[1:])
    assert len(hs.location_history("SIMOLD")) == 3
    hs.retention_once()
    assert len(hs.location_history("SIMOLD")) == 3
    close(hs)


def test_a_damaged_file_is_off(cfg):
    switches(cfg, store_history=True, export_coordinates=True)
    with open(os.path.join(cfg.station.data_dir, FILE), "w") as f:
        f.write("{")
    hs = open_station(cfg)
    assert not any(hs.location_policy.allows(u) for u in USES)
    close(hs)
