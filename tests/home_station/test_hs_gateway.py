# SPDX-License-Identifier: MIT
"""Profile B: the home station reads the REAL gateway (m17link_gateway with its simulated radio and the mock
Telegram, on loopback) through its REST API. Only a viewer token is accepted; operator and admin tokens are refused
so the home station can never send, cancel or authorize anything."""
import os
import time

import pytest
from .conftest import make_cfg

import gateway_stress as GS
from m17link_gateway import auth as GA
from m17link_home.station import HomeStation


@pytest.fixture(scope="module")
def gw(tmp_path_factory):
    live = GS.Live(str(tmp_path_factory.mktemp("gw")), telegram=True)
    yield live
    live.stop()


def station_for(tmp_path, gw, role):
    tok = GA.create_token(gw.gw.db, f"home-{role}-{time.time_ns()}", role)
    tf = tmp_path / "gw.token"
    tf.write_text(tok + "\n")
    os.chmod(tf, 0o600)
    cfg = make_cfg(tmp_path, station={"profile": "gateway"}, receiver={"adapter": "none"},
                   gateway={"url": f"http://127.0.0.1:{gw.port}", "token_file": str(tf), "poll_interval_s": 0.5})
    return HomeStation(cfg, start=False), tok


def send(gw, n, prefix):
    for i in range(n):
        while GS._station_send(gw.gw, GS.STATIONS[i % len(GS.STATIONS)], f"{prefix} {i}") is None:
            time.sleep(0.02)


def wait_count(gw, prefix, n, t=60):
    end = time.time() + t
    while time.time() < end:
        if gw.gw.core.db.scalar("SELECT COUNT(*) FROM messages WHERE direction = 'in' AND text LIKE ?",
                                (f"{prefix}%",)) >= n:
            return True
        time.sleep(0.1)
    return False


def test_viewer_token_ingests_simulated_messages(tmp_path, gw):
    hs, _ = station_for(tmp_path, gw, "viewer")
    hs.ingest_once()                                      # the first read: sets the cursor
    send(gw, 6, "SIMHOME")
    assert wait_count(gw, "SIMHOME", 6)
    for _ in range(3):
        hs.ingest_once()
        time.sleep(0.3)
    ms = [m for m in hs.list_messages(limit=500)["items"] if m["text"].startswith("SIMHOME")]
    assert len(ms) == 6
    assert all(m["label"] == "SIMULATED" for m in ms)            # the gateway says simulated: never shown as LIVE
    assert all("gateway" in m["receiver"] for m in ms)
    st = hs.receiver_status()
    assert st["status"] == "CONNECTED" and st["simulated"] is True
    assert hs.telegram_status()["configured"] is True
    hs.db.close()


def test_telegram_forwarding_state_is_followed(tmp_path, gw):
    hs, _ = station_for(tmp_path, gw, "viewer")
    hs.ingest_once()
    send(gw, 2, "TGFOLLOW")
    assert wait_count(gw, "TGFOLLOW", 2)
    end = time.time() + 30
    while time.time() < end:
        hs.ingest_once()
        ms = [m for m in hs.list_messages(limit=500)["items"] if m["text"].startswith("TGFOLLOW")]
        if len(ms) == 2 and all(m["fwd_state"] == "forwarded" for m in ms):
            break
        time.sleep(0.3)
    assert len(ms) == 2 and all(m["fwd_state"] == "forwarded" for m in ms)
    hs.db.close()


def test_burst_larger_than_a_page_is_caught_up(tmp_path, gw, monkeypatch):
    from m17link_home.adapters import gateway_api
    monkeypatch.setattr(gateway_api, "PAGE", 5)
    hs, _ = station_for(tmp_path, gw, "viewer")
    hs.ingest_once()
    send(gw, 23, "BURSTPG")
    assert wait_count(gw, "BURSTPG", 23)
    hs.ingest_once()
    ms = [m for m in hs.list_messages(limit=500)["items"] if m["text"].startswith("BURSTPG")]
    assert len(ms) == 23                                  # 5 pages of 5 read back to the cursor: none skipped
    hs.db.close()


def test_cursor_survives_restart_without_duplicates(tmp_path, gw):
    hs, _ = station_for(tmp_path, gw, "viewer")
    hs.ingest_once()
    send(gw, 3, "RESTARTGW")
    assert wait_count(gw, "RESTARTGW", 3)
    hs.ingest_once()
    hs.db.close()
    from m17link_home import config as C
    hs2 = HomeStation(C.from_dict({"station": {"name": "x", "profile": "gateway", "data_dir": hs.cfg.station.data_dir,
                                               "run_dir": hs.cfg.station.run_dir},
                                   "receiver": {"adapter": "none"},
                                   "gateway": {"url": hs.cfg.gateway.url, "token_file": hs.cfg.gateway.token_file},
                                   "services": {"watch": []}}), start=False)
    hs2.ingest_once()
    hs2.ingest_once()
    n = hs2.db.scalar("SELECT COUNT(*) FROM messages WHERE text LIKE 'RESTARTGW%'")
    assert n == 3
    hs2.db.close()


@pytest.mark.parametrize("role", ["operator", "admin"])
def test_more_powerful_tokens_are_refused(tmp_path, gw, role):
    from m17link_home.adapters.gateway_api import GatewayRefused
    hs, tok = station_for(tmp_path, gw, role)
    with pytest.raises(GatewayRefused):
        hs.ingest_once()                # the supervisor logs this as an error, with the fix
    hs.ingest_once()                    # and then stays idle: no further requests with that token
    assert hs.db.scalar("SELECT COUNT(*) FROM messages") == 0
    st = hs.receiver_status()
    assert st["status"] == "REFUSED" and "viewer" in st["detail"]
    assert tok not in repr(hs.overview()) and tok not in repr(hs.diagnostics())
    hs.db.close()


def test_gateway_down_is_reported_not_fatal(tmp_path):
    tf = tmp_path / "gw.token"
    tf.write_text("m17gw_00000000_unused\n")
    os.chmod(tf, 0o600)
    cfg = make_cfg(tmp_path, station={"profile": "gateway"}, receiver={"adapter": "none"},
                   gateway={"url": "http://127.0.0.1:9", "token_file": str(tf), "timeout_s": 0.5})
    hs = HomeStation(cfg, start=False)
    with pytest.raises(OSError):
        hs.ingest_once()
    assert hs.receiver_status()["status"] == "NOT_RESPONDING"
    assert "unused" not in repr(hs.receiver_status())
    hs.db.close()


def test_missing_token_file(tmp_path):
    cfg = make_cfg(tmp_path, station={"profile": "gateway"}, receiver={"adapter": "none"},
                   gateway={"url": "http://127.0.0.1:9"})
    hs = HomeStation(cfg, start=False)
    hs.ingest_once()
    assert hs.receiver_status()["status"] == "REFUSED"
    hs.db.close()


def test_gateway_contact_position_reaches_the_station_once(tmp_path, gw):
    """Phase 16D: a position the gateway heard (gateway schema 4, location_v1) is stored once, with the time it was
    received and no fix time: the dashboard never shows it as a fresh GPS fix."""
    from m17link.messenger import Contact
    t = time.time() - 7200
    with gw.gw.core.lock:
        gw.gw.core._on_station(Contact("4X1LOC", lat=31.77, lon=35.21, loc_heard=t, battery_pct=255))
    hs, _ = station_for(tmp_path, gw, "viewer")
    for _ in range(3):
        hs.ingest_once()
    rows = hs.db.query("SELECT * FROM locations WHERE callsign = '4X1LOC'")
    assert len(rows) == 1 and rows[0]["source"] == "gateway" and rows[0]["fix_time"] is None
    st = [s for s in hs.stations()["items"] if s["callsign"] == "4X1LOC"] if isinstance(hs.stations(), dict) else \
        [s for s in hs.stations() if s["callsign"] == "4X1LOC"]
    assert st and st[0]["location"]["fresh"] is False
    hs.db.close()
