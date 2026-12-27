# SPDX-License-Identifier: MIT
"""Phase 16 IR-8: m17link.location.v1 from the SDR receiver into the Home Station's Station Directory.

The chain is real: synthetic IQ -> the SDR decoder -> ReceiverRun's session log -> the Home Station's session-log
adapter -> its database -> its API. Synthetic stations and coordinates only; nothing is sent anywhere.
"""
import os

import pytest
from fastapi.testclient import TestClient

from .conftest import make_cfg

BASE = "http://127.0.0.1"


def _receive(sessions_dir, items, format_b=False):
    from m17link_sdr import config as SC
    from m17link_sdr.runner import ReceiverRun, make_source
    cfg = SC.Config()
    cfg.receiver.source = "synthetic"
    cfg.filters.allowed_sources = ["SIM1", "SIM2"]
    cfg.location.station_id = "sdr-test"
    cfg.location.format_b = format_b
    cfg.location.store_history = True        # this receiver keeps its positions: the opt-in in its own configuration
    src = make_source(cfg, items=items, realtime=False)
    run = ReceiverRun(cfg, src, None, log_root=sessions_dir)
    run.open()
    return run.run(seconds=30)


@pytest.fixture
def hs_loc(tmp_path):
    from m17link_home.station import HomeStation
    cfg = make_cfg(tmp_path, integrations={"station_map": True})
    hs = HomeStation(cfg, start=False)
    yield hs
    hs.sup.stop()
    hs.db.close()


def test_locations_reach_the_station_directory(hs_loc):
    hs = hs_loc
    sessions = hs.cfg.receiver.sessions_dir
    os.makedirs(sessions, exist_ok=True)
    _receive(sessions, [
        {"kind": "location", "text": "-0.5,-0.25", "src": "SIM1", "msg_id": 1},   # format v1; the (-1, 0) sign case
        {"kind": "location", "text": "-0.5,-0.25", "src": "SIM1", "msg_id": 1},   # the same report again
        {"kind": "sms", "text": "plain message", "src": "SIM1"},
    ])
    # a second receiver session with format B: a typed-in position, then META GNSS
    _receive(sessions, [
        {"kind": "location", "text": "32.1,34.8;src=fixed", "src": "SIM2", "msg_id": 2},
        {"kind": "meta_gnss", "text": "31.0,35.0|hello", "src": "SIM2"},
    ], format_b=True)
    while hs.ingest_once():
        pass
    hs.ingest_once()
    st = {s["callsign"]: s for s in hs.stations()}
    a = st["SIM1"]["location"]
    assert a["latitude"] == pytest.approx(-0.5, abs=1e-6) and a["longitude"] == pytest.approx(-0.25, abs=1e-6)
    assert a["position_source"] == "unknown"         # format v1 does not carry the source
    assert a["fix_valid"] is True and a["fix_time"] is None and a["age_basis"] == "received_at"
    assert len(hs.location_history("SIM1")) == 1, "a repeated report is suppressed by the decoder or the store"
    b = st["SIM2"]["location"]
    # META GNSS (later) replaced the typed-in position; the typed-in one stays in the history, never as a fix
    hist = hs.location_history("SIM2")
    assert {h["protocol"] for h in hist} == {"m17-meta-gnss", "m17-vd-location-v2"}
    fixed = [h for h in hist if h["position_source"] == "fixed"]
    assert len(fixed) == 1 and fixed[0]["fix_valid"] is False
    assert b["latitude"] == pytest.approx(31.0, abs=1e-4)
    # the text message still arrived; no location ever became a message
    msgs = hs.db.query("SELECT text FROM messages")
    assert [m["text"] for m in msgs] == ["hello", "plain message"] or sorted(m["text"] for m in msgs) == [
        "hello", "plain message"]
    # nothing reached a forwarding state because of a location
    assert hs.db.scalar("SELECT COUNT(*) FROM locations") == len(hs.location_history("SIM1")) + len(hist)


def test_fixed_and_missing_fix_are_never_fresh(hs_loc):
    from m17link_home import store
    from m17link_home.db import utcnow
    hs = hs_loc
    now = utcnow()
    with hs.db.tx() as c:
        store.apply(c, [
            {"type": "location", "source": "sdr", "ext_id": "a", "callsign": "SIM3", "latitude": 31.0,
             "longitude": 34.0, "fix_valid": False, "position_source": "fixed", "received_at": now},
            {"type": "location", "source": "sdr", "ext_id": "b", "callsign": "SIM4", "latitude": None,
             "longitude": None, "fix_valid": False, "received_at": now},
            {"type": "location", "source": "sdr", "ext_id": "c", "callsign": "SIM5", "latitude": 31.0,
             "longitude": 34.0, "fix_valid": True, "position_source": "gps", "received_at": now},
            {"type": "location", "source": "sdr", "ext_id": "d", "callsign": "SIM6", "latitude": 31.0,
             "longitude": 34.0, "fix_valid": True, "position_source": "gps", "received_at": "2020-01-01T00:00:00.000Z"},
        ])
    st = {s["callsign"]: s for s in hs.stations()}
    assert st["SIM3"]["location"]["fresh"] is False and st["SIM3"]["location"]["fix_valid"] is False
    assert st["SIM4"]["location"] is None             # no position: nothing shown, nothing invented
    assert st["SIM5"]["location"]["fresh"] is True
    assert st["SIM6"]["location"]["fresh"] is False   # old


def test_out_of_order_reports_do_not_move_back(hs_loc):
    from m17link_home import store
    hs = hs_loc
    with hs.db.tx() as c:
        store.apply(c, [{"type": "location", "source": "sdr", "ext_id": "new", "callsign": "SIM7", "latitude": 2.0,
                         "longitude": 2.0, "fix_valid": True, "received_at": "2026-01-01T00:00:10.000Z"}])
        store.apply(c, [{"type": "location", "source": "sdr", "ext_id": "old", "callsign": "SIM7", "latitude": 1.0,
                         "longitude": 1.0, "fix_valid": True, "received_at": "2026-01-01T00:00:05.000Z"}])
        out = store.apply(c, [{"type": "location", "source": "sdr", "ext_id": "new", "callsign": "SIM7",
                               "latitude": 9.0, "longitude": 9.0, "fix_valid": True,
                               "received_at": "2026-01-01T00:00:10.000Z"}])
    assert out["locations"] == []                     # the duplicate id was ignored
    loc = {s["callsign"]: s for s in hs.stations()}["SIM7"]["location"]
    assert (loc["latitude"], loc["longitude"]) == (2.0, 2.0)
    assert [h["latitude"] for h in hs.location_history("SIM7")] == [2.0, 1.0]


def test_api_and_export_need_explicit_confirmation(hs_loc):
    from m17link_home import store
    from m17link_home.db import utcnow
    from m17link_home.web.app import create_app
    hs = hs_loc
    with hs.db.tx() as c:
        store.apply(c, [{"type": "location", "source": "sdr", "ext_id": "x", "callsign": "SIM8", "latitude": 31.0,
                         "longitude": 34.0, "fix_valid": True, "position_source": "gps", "received_at": utcnow()}])
    tok, _ = hs.tokens.create("viewer-test", "viewer", created_by="test")
    c = TestClient(create_app(hs), base_url=BASE)
    H = {"Authorization": f"Bearer {tok}"}
    r = c.get("/api/v1/stations", headers=H).json()
    assert r["location"]["enabled"] is True and r["location"]["map_url"].startswith("http://127.0.0.1:8417")
    assert [s["location"]["latitude"] for s in r["items"] if s["callsign"] == "SIM8"] == [31.0]
    assert c.get("/api/v1/stations/SIM8/locations", headers=H).json()["items"][0]["position_source"] == "gps"
    plain = c.get("/api/v1/stations-export", headers=H).json()
    assert all("location" not in s for s in plain["stations"])
    # S8-22: asking is not enough, the station's own switch must be on too (the coordinator's decision, 2026-12-26)
    r = c.get("/api/v1/stations-export?include_locations=true", headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "location_export_off"
    hs.set_location_switch("export_coordinates", True, "test")
    full = c.get("/api/v1/stations-export?include_locations=true", headers=H).json()
    assert [s["location"]["latitude"] for s in full["stations"] if s["callsign"] == "SIM8"] == [31.0]
    acts = [a["action"] for a in hs.db.query("SELECT action FROM audit ORDER BY id")]
    assert "stations.export" in acts and "stations.export.locations" in acts
    c.close()


def test_locations_off_by_default(station):
    assert station.cfg.integrations.station_map is False
    assert all("location" not in s for s in station.stations(include_location=False))
