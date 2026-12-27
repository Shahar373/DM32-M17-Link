# SPDX-License-Identifier: MIT
"""Phase 16G: the 35 end-to-end scenarios (docs/phase16/END_TO_END_TESTS.md), software only.

Each test is named after its scenario number. Real components wherever possible (see conftest.py); radios, SDR
hardware, Telegram and the Internet are simulated or mocked. Nothing transmits and nothing leaves the machine.
"""
import json
import os
import re
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from .conftest import BASE, ingest_all, receive

SMS = {"kind": "sms", "text": "hello from SIM1", "src": "SIM1"}


def sessions(hs):
    d = hs.cfg.receiver.sessions_dir
    os.makedirs(d, exist_ok=True)
    return d


def msgs(hs):
    return hs.db.query("SELECT * FROM messages ORDER BY received_at, id")


def events_of(summary, name):
    p = os.path.join(summary["log_dir"], "events.jsonl")
    return [e for e in (json.loads(x) for x in open(p, encoding="utf-8")) if e["event"] == name]


def map_ingest(eng, events):
    return [r.outcome for r in eng.ingest_many([json.loads(json.dumps(e)) for e in events], "test")]


# ---- 1-4: message path -------------------------------------------------------------------------------------------
def test_s01_synthetic_message_through_the_sdr_decoder(tmp_path):
    _, s = receive(tmp_path, [SMS, {"kind": "vd_packet", "text": "packet text", "src": "SIM2"}])
    got = {(e["src"], e["text"]) for e in events_of(s, "MESSAGE_DECODED")}
    assert got == {("SIM1", "hello from SIM1"), ("SIM2", "packet text")}


def test_s02_decoded_message_into_home_station(make_home):
    hs = make_home()
    receive(sessions(hs), [SMS])
    ingest_all(hs)
    m = msgs(hs)
    assert [(x["src"], x["text"], x["label"]) for x in m] == [("SIM1", "hello from SIM1", "SYNTHETIC")]
    assert m[0]["validation"]


def test_s03_message_displayed_in_the_dashboard(make_home):
    from m17link_home.web.app import create_app
    hs = make_home()
    receive(sessions(hs), [SMS])
    ingest_all(hs)
    tok, _ = hs.tokens.create("viewer", "viewer", created_by="test")
    c = TestClient(create_app(hs), base_url=BASE)
    page = c.get("/")
    assert page.status_code == 200 and "<html" in page.text.lower()
    r = c.get("/api/v1/messages", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200 and [m["text"] for m in r.json()["items"]] == ["hello from SIM1"]
    c.close()


def test_s04_message_to_a_mock_telegram_service(make_home):
    from m17link_sdr.telegram import MockBotApi
    hs = make_home()
    api = MockBotApi()
    receive(sessions(hs), [SMS], api=api, telegram=True)
    assert len(api.sent) == 1 and "hello from SIM1" in api.sent[0]["text"]
    assert "SYNTHETIC" in api.sent[0]["text"]           # never presented as a message from the air
    ingest_all(hs)
    assert [m["fwd_state"] for m in msgs(hs)] == ["forwarded"]


# ---- 5-8: location path and identity -----------------------------------------------------------------------------
def test_s05_synthetic_location_through_the_decoder_to_the_map(tmp_path, make_map):
    jl = tmp_path / "loc.jsonl"
    receive(tmp_path / "s", [{"kind": "location", "text": "31.25,34.75", "src": "SIM1", "msg_id": 7}],
            jsonl=str(jl))
    evs = [json.loads(x) for x in jl.read_text().splitlines()]
    _, _, eng = make_map()
    assert map_ingest(eng, evs) == ["position"]
    snap = eng.snapshot()
    assert len(snap) == 1 and snap[0]["callsign"] == "SIM1"
    pos = snap[0]["position"]
    assert abs(pos["lat"] - 31.25) < 1e-6 and abs(pos["lon"] - 34.75) < 1e-6


def _pin_decoder_clock(monkeypatch, t):
    """The SDR decoder stamps each reception with time.time(). A VD v1 location carries no fix time, so its event_id
    holds received_time // 30 (m17link.location.vd_location_event). On the wall clock two receivers can land on either
    side of a 30 s boundary and get different ids, which made S06 fail at random. Pin the decoder's clock instead."""
    import types
    from m17link_sdr import decoder
    monkeypatch.setattr(decoder, "time", types.SimpleNamespace(time=lambda: t))


def test_s06_duplicate_reception_through_two_receivers(tmp_path, make_home, make_map, monkeypatch):
    hs = make_home()
    item = {"kind": "location", "text": "31.5,34.5", "src": "SIM1", "msg_id": 11}
    ja, jb = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    # One transmission, heard by two receivers 0.25 s apart, both well inside one 30 s window. The window that
    # straddles a boundary is a known limit, recorded in docs/post-rc1/LOCATION_DEDUP_WINDOW.md.
    t0 = (time.time() // 30) * 30 + 10.0
    _pin_decoder_clock(monkeypatch, t0)
    receive(sessions(hs), [dict(item), SMS], jsonl=str(ja), station_id="sdr-a")
    _pin_decoder_clock(monkeypatch, t0 + 0.25)
    receive(sessions(hs), [dict(item), SMS], jsonl=str(jb), station_id="sdr-b")
    _, _, eng = make_map()
    out = map_ingest(eng, [json.loads(x) for x in ja.read_text().splitlines()] +
                     [json.loads(x) for x in jb.read_text().splitlines()])
    assert out == ["position", "duplicate"]              # one position, the second receiver's copy flagged
    ingest_all(hs)
    m = msgs(hs)
    assert len(m) == 2 and sum(1 for x in m if x["duplicate_of"]) == 1   # both kept, one marked as a repeat


def test_s07_identity_across_channel_changes(tmp_path, make_map):
    from m17link import location as L
    _, _, eng = make_map()
    t = time.time()
    evs = [L.vd_location_event({"latitude": 31.0 + i * 0.01, "longitude": 34.0, "altitude_m": None, "fix_time": None,
                                "position_source": None, "fix_dimension": None, "version": 1}, callsign="SIM3",
                               source="sdr-a", received_time=t + i, channel=ch, frequency_hz=f, message_id=i)
           for i, (ch, f) in enumerate([("70cm-a", 433_475_000), ("70cm-b", 433_500_000), ("2m", 144_800_000)])]
    assert map_ingest(eng, evs) == ["position"] * 3
    assert [s["callsign"] for s in eng.snapshot()] == ["SIM3"]


def test_s08_identity_across_receiver_changes(make_home):
    hs = make_home()
    receive(sessions(hs), [SMS], receiver={"device_name": "Receiver A"})
    receive(sessions(hs), [{"kind": "sms", "text": "second", "src": "SIM1"}])
    ingest_all(hs)
    st = [s for s in hs.stations() if s["callsign"] == "SIM1"]
    assert len(st) == 1 and st[0]["messages"] == 2


# ---- 9-13: restarts --------------------------------------------------------------------------------------------
def test_s09_station_restart_keeps_data_and_reads_nothing_twice(tmp_path, make_home):
    from m17link_home.station import HomeStation
    hs = make_home()
    receive(sessions(hs), [SMS])
    ingest_all(hs)
    cfg = hs.cfg
    hs.sup.stop()
    hs.db.close()
    hs2 = HomeStation(cfg, start=False)
    try:
        assert ingest_all(hs2) == 0
        assert [m["text"] for m in msgs(hs2)] == ["hello from SIM1"]
        receive(sessions(hs2), [{"kind": "sms", "text": "after restart", "src": "SIM2"}])
        ingest_all(hs2)
        assert sorted(m["text"] for m in msgs(hs2)) == ["after restart", "hello from SIM1"]
    finally:
        hs2.sup.stop()
        hs2.db.close()


def test_s10_receiver_restart_after_a_crash_is_reported_and_not_resent(make_home):
    from m17link_sdr.runner import ReceiverRun, make_source
    from m17link_sdr.telegram import MockBotApi, TelegramError
    from .conftest import sdr_cfg
    hs = make_home()
    cfg = sdr_cfg(telegram=True)
    api = MockBotApi()
    api.fail = [TelegramError("network", "simulated outage")] * 50
    run = ReceiverRun(cfg, make_source(cfg, items=[SMS], realtime=False), api, log_root=sessions(hs))
    run.open()
    t_end = time.time() + 15                 # decode (not close): the message waits for a failing Telegram
    while time.time() < t_end and not any(e.get("event") == "TELEGRAM_FAILED" for e in _events(run)):
        if not run.step(0.5):
            break
    run.log.abandon()                        # IR-6: the process dies (no clean SESSION_END)
    sent_before = len(api.sent)
    ingest_all(hs)
    receive(sessions(hs), [{"kind": "sms", "text": "after the crash", "src": "SIM2"}])
    ingest_all(hs)
    st = {m["text"]: m["fwd_state"] for m in msgs(hs)}
    assert st["hello from SIM1"] in ("interrupted", "retrying", "failed")
    assert len(api.sent) == sent_before      # nobody re-sent it
    kinds = [e["kind"] for e in hs.db.query("SELECT kind FROM events")]
    assert "session_interrupted" in kinds


def test_s11_gateway_restart(tmp_path):
    sys_path_gateway_tests()
    from conftest_gw import Harness
    h = Harness(tmp_path, telegram={"enabled": True, "mode": "mock", "admins": [1001]})
    try:
        h.connected()
        radio, _ = h.core.submit_message("web", "op", "radio", "4X1BBB", "store and forward", actor="t")
        tg, _ = h.core.submit_message("web", "op", "telegram", "1001", "to telegram", actor="t")
        h.core.db.execute("UPDATE messages SET state = 'SUBMITTED' WHERE id = ?", (tg["id"],))
        core = h.restart()
        assert core.get_message(radio["id"])["text"] == "store and forward"
        assert core.get_message(radio["id"])["authorized_by"] is None      # a restart never authorizes
        assert core.get_message(tg["id"])["state"] == "UNCERTAIN"         # IR-1: never re-sent by itself
    finally:
        h.close()


def test_s12_map_restart_keeps_stations_and_dedupe(tmp_path, make_map):
    from m17link import location as L
    from m17link_station_map.engine import Engine
    from m17link_station_map.store import Store
    cfg, st, eng = make_map()
    ev = L.vd_location_event({"latitude": 30.5, "longitude": 34.9, "altitude_m": None, "fix_time": None,
                              "position_source": None, "fix_dimension": None, "version": 1}, callsign="SIM1",
                             source="sdr-a", received_time=time.time(), message_id=5)
    assert map_ingest(eng, [ev]) == ["position"]
    st.close()
    st2 = Store(cfg.db_path)
    try:
        eng2 = Engine(cfg, st2)
        eng2.allow_simulation = True
        assert [s["callsign"] for s in eng2.snapshot()] == ["SIM1"]
        assert map_ingest(eng2, [ev]) == ["duplicate"]
    finally:
        st2.close()


def test_s13_database_restart_integrity(make_home):
    from m17link_home.db import Database
    hs = make_home()
    receive(sessions(hs), [SMS])
    ingest_all(hs)
    path = hs.db.path
    hs.db.close()
    db = Database(path)
    try:
        assert db.integrity() == "ok"
        assert db.query("SELECT text FROM messages")[0]["text"] == "hello from SIM1"
    finally:
        db.close()
    hs.db = Database(path)


def _events(run):
    p = os.path.join(run.log.dir, "events.jsonl")
    run.log._ev.flush()
    return [json.loads(x) for x in open(p, encoding="utf-8") if x.strip()]


def sys_path_gateway_tests():
    """The gateway's own step-by-step harness (tests/gateway/conftest.py), loaded under another module name."""
    import importlib.util
    import sys
    if "conftest_gw" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "conftest_gw", os.path.join(os.path.dirname(__file__), "..", "gateway", "conftest.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules["conftest_gw"] = mod


# ---- 14-15: delivery and database faults ------------------------------------------------------------------------
def _gateway(tmp_path, **tg):
    sys_path_gateway_tests()
    from conftest_gw import make_cfg
    from m17link_gateway.app import Gateway
    from m17link_gateway.telegram import MockTelegramApi
    api = MockTelegramApi()
    cfg = make_cfg(tmp_path, telegram={"enabled": True, "mode": "mock", "admins": [1001], "notify_users": [1001], **tg},
                   api={"rate_limit_per_min": 10000})
    return Gateway(cfg, telegram_api=api, start=False), api


def _pump(gw, fn, t=8):
    from m17link_gateway.core import wait_until
    return wait_until(fn, t, step=gw.core.step, interval=0.002)


def test_s14_interrupted_external_delivery(tmp_path):
    gw, api = _gateway(tmp_path)
    try:
        assert _pump(gw, lambda: gw.core.radio.connected)
        api.lose_replies = 1
        with gw.core.lock:
            gw.core.sim.station("4X1AAA").send("4X1GW", "reply lost on the way back")
        assert _pump(gw, lambda: any(m["state"] == "UNCERTAIN" for m in gw.core.list_messages(channel="telegram")))
        for _ in range(100):
            gw.core.step()
        assert len([s for s in api.sent if "reply lost" in s["text"]]) == 1     # not re-sent automatically
    finally:
        gw.stop()


def test_s15_temporary_database_unavailability(make_home):
    hs = make_home()
    receive(sessions(hs), [SMS, {"kind": "sms", "text": "second", "src": "SIM2"}])
    hs.db.conn.execute("PRAGMA busy_timeout = 100")
    blocker = sqlite3.connect(hs.db.path, timeout=0.1)
    blocker.execute("BEGIN EXCLUSIVE")                  # another process holds the database
    with pytest.raises(sqlite3.OperationalError):
        hs.ingest_once()
    blocker.rollback()
    blocker.close()
    ingest_all(hs)                                       # nothing lost, nothing twice
    assert sorted(m["text"] for m in msgs(hs)) == ["hello from SIM1", "second"]


# ---- 16-22: location rules ----------------------------------------------------------------------------------------
def _loc(cs="SIM1", lat=31.0, lon=34.0, t=None, src="sdr-a", mid=1, fix_time=None, consent="shared"):
    from m17link import location as L
    ev = L.vd_location_event({"latitude": lat, "longitude": lon, "altitude_m": None, "fix_time": fix_time,
                              "position_source": "gps" if fix_time else None, "fix_dimension": None,
                              "version": 2 if fix_time else 1}, callsign=cs, source=src,
                             received_time=t or time.time(), message_id=mid)
    ev["consent_state"] = consent
    return ev


def test_s16_missing_gps_fix(tmp_path, make_map, make_home):
    from m17link import location as L
    _, s = receive(tmp_path / "s", [{"kind": "meta_gnss", "text": "31.0,35.0;src=none|text under it", "src": "SIM1"}])
    assert events_of(s, "LOCATION") == []                                   # no position invented
    assert [e["text"] for e in events_of(s, "MESSAGE_DECODED")] == ["text under it"]
    g = L.decode_meta_gnss(L.encode_meta_gnss(31.0, 35.0, validity=0))
    ev = L.meta_gnss_event(g, callsign="SIM1", source="sdr-a", received_time=time.time())
    assert ev["latitude"] is None and ev["fix_valid"] is False
    _, _, eng = make_map()
    assert map_ingest(eng, [ev]) == ["no_fix"]
    assert eng.snapshot()[0]["position"] is None


def test_s17_delayed_location_is_not_fresh(make_map, make_home):
    from m17link_home import store
    _, _, eng = make_map()
    old = time.time() - 3 * 3600
    assert map_ingest(eng, [_loc(t=old)]) == ["position"]
    assert eng.snapshot()[0]["status"] not in ("current", "recent")
    hs = make_home(integrations={"station_map": True})
    with hs.db.tx() as c:
        store.apply(c, [{"type": "location", "source": "sdr", "ext_id": "d1", "callsign": "SIM1", "latitude": 31.0,
                         "longitude": 34.0, "fix_valid": True, "received_at": "2026-01-01T00:00:00.000Z"}])
    assert hs.stations()[0]["location"]["fresh"] is False


def test_s18_out_of_order_events(make_map):
    _, _, eng = make_map()
    now = time.time()
    out = map_ingest(eng, [_loc(lat=31.2, t=now, mid=2), _loc(lat=31.1, t=now - 60, mid=1)])
    assert out[0] == "position" and out[1] in ("late", "position")
    assert abs(eng.snapshot()[0]["position"]["lat"] - 31.2) < 1e-9          # the newer position stays current


def test_s19_invalid_or_malformed_input(tmp_path, make_map, make_home):
    from m17link import location as L
    from m17link import vdata
    _, _, eng = make_map()
    res = eng.ingest_many([{"schema_version": "m17link.location.v1"}, "not json", {"callsign": "X" * 500}], "t")
    assert all(r.outcome == "rejected" for r in res)
    with pytest.raises(L.LocationError):
        L.decode_vd_location(b"\x00" * 7)
    with pytest.raises(Exception):
        vdata.decode(b"\xff\x00garbage")
    hs = make_home()
    receive(sessions(hs), [SMS])
    d = sorted(os.listdir(sessions(hs)))[-1]
    with open(os.path.join(sessions(hs), d, "events.jsonl"), "a", encoding="utf-8") as f:
        f.write('{"event": "MESSAGE_DECODED", "msg_id": \n{garbage}\n')        # a torn write, then garbage
    ingest_all(hs)
    assert [m["text"] for m in msgs(hs)] == ["hello from SIM1"]


def test_s20_unknown_protocol_versions(tmp_path, make_map):
    _, _, eng = make_map()
    ev = _loc()
    ev["schema_version"] = "m17link.location.v9"
    assert map_ingest(eng, [ev]) == ["rejected"]
    _, s = receive(tmp_path / "s", [{"kind": "location", "text": "31.0,34.0;src=gps;fix=1700000000", "src": "SIM1",
                                     "msg_id": 3}])
    assert events_of(s, "LOCATION") == []           # format B is refused by a default (v1) receiver


def test_s21_stale_location(make_map):
    cfg, _, eng = make_map()
    t = time.time() - cfg.thresholds.stale_s - 10
    map_ingest(eng, [_loc(t=t)])
    assert eng.snapshot()[0]["status"] == "old"


def test_s22_consent_disabled(make_map, make_home):
    _, _, eng = make_map()
    assert map_ingest(eng, [_loc(mid=1)]) == ["position"]
    assert map_ingest(eng, [_loc(mid=2, consent="withdrawn")]) == ["withdrawn"]
    snap = eng.snapshot()[0]
    assert snap["status"] == "sharing_disabled" and snap["position"] is None
    hs = make_home()                                    # Home Station: positions off unless configured
    assert hs.cfg.integrations.station_map is False
    from m17link_home.web.app import create_app
    tok, _ = hs.tokens.create("v", "viewer", created_by="t")
    c = TestClient(create_app(hs), base_url=BASE)
    from m17link_home import store
    with hs.db.tx() as tx:                              # one that is stored: the answer says "withheld", never where (S8-22)
        store.apply(tx, [{"type": "location", "source": "sdr", "ext_id": "x", "callsign": "SIM1", "latitude": 31.951234, "longitude": 35.054321,
                          "received_at": "2026-06-01T12:00:00.000Z"}])
    r = c.get("/api/v1/stations/SIM1/locations", headers={"Authorization": f"Bearer {tok}"})
    assert r.json()["position_withheld"] is True and len(r.json()["items"]) == 1
    assert not re.search(r"(?<!\d{8})(?<!\d\d:\d\d:)(?:31\.95|35\.05)", r.text)      # and not the seconds of a time
    c.close()


# ---- 23-25: connectivity, tiles, timestamps -----------------------------------------------------------------------
def test_s23_no_internet_store_and_forward(tmp_path):
    gw, api = _gateway(tmp_path)
    try:
        assert _pump(gw, lambda: gw.core.radio.connected)
        api.outage = True
        with gw.core.lock:
            gw.core.sim.station("4X1BBB").send("4X1GW", "while offline")
        assert _pump(gw, lambda: gw.telegram.outage_since is not None)
        m = gw.core.list_messages(channel="telegram")[0]
        assert m["state"] == "QUEUED"
        api.outage = False
        gw.core.db.execute("UPDATE message_queue SET not_before = NULL")
        gw.telegram._next_send = 0
        assert _pump(gw, lambda: gw.core.get_message(m["id"])["state"] == "SENT")
    finally:
        gw.stop()


def test_s24_missing_offline_map_tiles(tmp_path):
    from m17link_station_map import config as MC
    from m17link_station_map.server import create_app
    cfg = MC.Config(data_dir=str(tmp_path / "m"))
    app = create_app(cfg)
    with TestClient(app, base_url="http://127.0.0.1:8417") as c:
        r = c.get("/tiles/no-such-map/5/10/10.png")
        assert r.status_code == 404 and r.headers.get("X-Tile") == "missing"
        assert c.get("/static/missing-tile.svg").status_code == 200
        assert c.get("/").status_code == 200


def test_s25_duplicate_timestamps(tmp_path, make_home):
    from m17link_home import store
    hs = make_home()
    same = "2026-06-01T12:00:00.000Z"
    recs = [{"type": "message", "source": "sdr", "ext_id": f"m{i}", "session": "s", "receiver": "r", "src": "SIM1",
             "dst": "@ALL", "can": 0, "text": f"same time {i}", "format": "sms", "label": "SYNTHETIC",
             "validation": "CRC valid", "received_at": same, "fwd_state": "not_configured"} for i in range(5)]
    with hs.db.tx() as c:
        store.apply(c, recs)
    assert len(msgs(hs)) == 5
    gw, _ = _gateway(tmp_path / "gw")                   # the gateway pages them with the (created_at, id) cursor
    try:
        for i in range(7):
            gw.core.submit_message("web", "op", "radio", "4X1AAA", f"g{i}", actor="t")
        gw.core.db.execute("UPDATE messages SET created_at = ?", (same,))
        got, cur = [], None
        from m17link_gateway.web.server import encode_cursor
        while True:
            page = gw.core.list_messages(limit=3, before_key=cur)
            got += [m["id"] for m in page]
            if len(page) < 3:
                break
            cur = (page[-1]["created_at"], page[-1]["id"])
        assert len(got) == len(set(got)) == 7
        assert encode_cursor(same, got[0])
    finally:
        gw.stop()


# ---- 26-29: lifecycle -----------------------------------------------------------------------------------------------
def test_s26_shutdown_during_active_processing(make_home):
    from m17link_sdr.telegram import MockBotApi, TelegramError
    hs = make_home()
    api = MockBotApi()
    api.fail = [TelegramError("network", "simulated outage")] * 500
    _, s = receive(sessions(hs), [SMS], api=api, telegram=True)     # close() while the message still waits
    assert [m["text"] for m in s["not_forwarded"]] == ["hello from SIM1"]
    assert api.sent == []
    ingest_all(hs)
    m = msgs(hs)[0]
    assert m["fwd_state"] in ("failed", "interrupted")              # reported, never silently "sent"
    ends = events_of(s, "SESSION_END")
    assert ends and ends[0]["summary"]["not_forwarded"]


def test_s27_backup_and_restore(tmp_path, make_home):
    from m17link_home import backup
    from m17link_home.db import Database
    hs = make_home(integrations={"station_map": True})
    receive(sessions(hs), [SMS, {"kind": "location", "text": "31.5,34.8", "src": "SIM1", "msg_id": 9}])
    ingest_all(hs)
    before = (len(msgs(hs)), hs.db.scalar("SELECT COUNT(*) FROM locations"))
    assert before[0] == 1 and before[1] >= 1
    info = backup.create(hs.db, hs.cfg, str(tmp_path / "bk"), tag="s27")
    hs.db.execute("DELETE FROM messages")
    hs.db.execute("DELETE FROM locations")
    path = hs.db.path
    hs.db.close()
    backup.restore(info["path"], path)
    db = Database(path)
    try:
        assert (db.scalar("SELECT COUNT(*) FROM messages"), db.scalar("SELECT COUNT(*) FROM locations")) == before
        assert any(".pre-restore-" in f for f in os.listdir(os.path.dirname(path)))   # the old one is kept
    finally:
        db.close()


def test_s28_upgrade_and_rollback(tmp_path):
    from m17link_home.db import Database, DatabaseError, SCHEMA_VERSION
    p = str(tmp_path / "h.sqlite3")
    db = Database(p, migrate=False)
    db.migrate(target=1)                                            # a Phase 15 station
    db.conn.execute("INSERT INTO stations (callsign, first_seen, last_seen) VALUES ('SIM1', 'a', 'b')")
    assert db.version() == 1
    db.close()
    db = Database(p)                                                # upgrade
    assert db.version() == SCHEMA_VERSION == 2
    assert db.one("SELECT callsign, loc_lat FROM stations")["callsign"] == "SIM1"
    db.conn.execute("PRAGMA user_version = 99")                     # rolled back software, newer database
    db.close()
    with pytest.raises(DatabaseError):
        Database(p)
    sys_path_gateway_tests()
    from m17link_gateway import db as GD
    g = str(tmp_path / "g.sqlite3")
    c = sqlite3.connect(g)
    c.execute("PRAGMA user_version = 99")
    c.close()
    with pytest.raises(GD.DbError):
        GD.Database(g)


def test_s29_pagination(make_home):
    from m17link_home import store
    hs = make_home()
    recs = [{"type": "message", "source": "sdr", "ext_id": f"p{i}", "session": "s", "receiver": "r", "src": "SIM1",
             "dst": "@ALL", "can": 0, "text": f"page {i}", "format": "sms", "label": "SYNTHETIC",
             "validation": "CRC valid", "received_at": f"2026-06-01T12:00:{i % 60:02d}.000Z",
             "fwd_state": "not_configured"} for i in range(130)]
    with hs.db.tx() as c:
        store.apply(c, recs)
    seen, before = [], ""
    while True:
        page = hs.list_messages(limit=50, before=before)
        items = page["items"] if isinstance(page, dict) else page
        seen += [m["ext_id"] if "ext_id" in m else m["id"] for m in items]
        nxt = page.get("next") if isinstance(page, dict) else None
        if not nxt:
            break
        before = nxt
    assert len(seen) == len(set(seen)) == 130


# ---- 30-35: environment and robustness -------------------------------------------------------------------------------
@pytest.mark.parametrize("app", ["home_station/m17link_home/web/static/i18n.js",
                                 "station_map/m17link_station_map/web/i18n.js"])
def test_s30_hebrew_ui_strings_complete(app):
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = ("global.window={};import('file://'+require('path').resolve(process.argv[1])).then(mod=>{"
          "const I=window.I18N||mod.STRINGS;"
          "console.log(JSON.stringify(Object.keys(I.en).filter(k=>!(k in I.he))))})")
    out = subprocess.run(["node", "-e", js, os.path.join(os.path.dirname(__file__), "..", "..", app)],
                         capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == []


def test_s30_hebrew_text_end_to_end(make_home):
    hs = make_home()
    receive(sessions(hs), [{"kind": "sms", "text": "שלום, הכול תקין 73", "src": "SIM1"}])
    ingest_all(hs)
    assert msgs(hs)[0]["text"] == "שלום, הכול תקין 73"


def test_s31_windows_paths(tmp_path):
    from m17link import devlock
    assert devlock.key_for("COM3") == "COM3"
    assert "\\" not in devlock.key_for(r"\\.\COM12") and "COM12" in devlock.key_for(r"\\.\COM12")
    assert os.sep not in devlock.key_for(r"C:\dev\x") and "/" not in devlock.key_for(r"C:\dev\x")
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    assert os.path.exists(os.path.join(root, "tools", "demo", "launch_demo.bat"))
    lk = devlock.DeviceLock(str(tmp_path / "run dir with spaces"), devlock.key_for("COM3"), "test")
    lk.acquire()
    lk.release()


def test_s32_resource_exhaustion(tmp_path, make_home):
    sys_path_gateway_tests()
    from conftest_gw import Harness
    from m17link_gateway.core import QueueFull
    h = Harness(tmp_path / "gw", messages={"queue_limit": 3, "per_destination_limit": 10})
    try:
        for i in range(3):
            h.core.submit_message("web", "op", "radio", "4X1AAA", f"q{i}", actor="t")
        with pytest.raises(QueueFull):
            h.core.submit_message("web", "op", "radio", "4X1AAA", "one too many", actor="t")
    finally:
        h.close()
    hs = make_home()                                                  # a full data disk: writes pause, nothing lost
    hs.disk.usage = lambda p: (1000 << 20, 999 << 20, 1 << 20)
    hs.disk.check()
    assert hs.disk.level == "full"
    from m17link_home.station import DatabaseError
    with pytest.raises(DatabaseError):
        hs.make_backup("t")
    from m17link_station_map import config as MC
    from m17link_station_map.server import create_app
    with TestClient(create_app(MC.Config(data_dir=str(tmp_path / "m"))), base_url="http://127.0.0.1:8417") as c:
        r = c.post("/api/v1/events", content=b"[" + b"{}," * 400_000 + b"{}]",
                   headers={"content-type": "application/json"})
        assert r.status_code in (401, 403, 413)


def test_s33_disabled_optional_components(tmp_path, make_home):
    _, s = receive(tmp_path / "s", [{"kind": "location", "text": "31.5,34.8", "src": "SIM1", "msg_id": 1}, SMS],
                   decode_location=False)
    assert events_of(s, "LOCATION") == []                             # location decoding off: messages still flow
    assert [e["text"] for e in events_of(s, "MESSAGE_DECODED")] == ["hello from SIM1"]
    hs = make_home()                                                  # no Telegram, no map: the station still works
    assert hs.cfg.integrations.station_map is False
    receive(sessions(hs), [SMS])
    ingest_all(hs)
    assert msgs(hs)[0]["fwd_state"] == "not_configured"


def test_s34_pure_noise(tmp_path, make_home):
    hs = make_home()
    _, s = receive(sessions(hs), [{"kind": "silence", "seconds": 4.0}])
    assert events_of(s, "MESSAGE_DECODED") == [] and events_of(s, "LOCATION") == []
    ingest_all(hs)
    assert msgs(hs) == [] and hs.db.scalar("SELECT COUNT(*) FROM locations") == 0


def test_s35_long_running_mixed_activity(tmp_path, make_home, make_map):
    """Short in CI; the 60-minute run is tools/phase16/endurance.py (docs/phase16/ENDURANCE.md)."""
    hs = make_home(integrations={"station_map": True})
    _, _, eng = make_map()
    items = []
    for i in range(12):
        items.append({"kind": "sms", "text": f"mixed {i}", "src": f"SIM{1 + i % 3}"})
        if i % 3 == 0:
            items.append({"kind": "location", "text": f"31.{i},34.{i}", "src": f"SIM{1 + (i // 3) % 3}",
                          "msg_id": i + 1})
        if i % 4 == 0:
            items.append({"kind": "silence", "seconds": 0.5})
    for rx in ("sdr-a", "sdr-b"):                                    # two receivers hear everything
        _, s = receive(sessions(hs), items, station_id=rx)
        map_ingest(eng, [e["location_v1"] for e in events_of(s, "LOCATION")])
    ingest_all(hs, rounds=10)
    texts = [m["text"] for m in msgs(hs) if m["duplicate_of"] is None]
    assert sorted(texts) == sorted(f"mixed {i}" for i in range(12))
    assert {v["callsign"] for v in eng.snapshot()} == {"SIM1", "SIM2", "SIM3"}
    assert hs.db.scalar("PRAGMA integrity_check") == "ok"
