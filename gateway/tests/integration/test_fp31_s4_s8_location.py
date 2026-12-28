# SPDX-License-Identifier: MIT
"""SIMULATION. What Session 8 found in candidate 3 about locations (S8-63 to S8-67, S8-72): docs/fp31/LOCATION_POLICY.md."""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from m17link import location_policy
from m17link_vgw import locbackup
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import RxFrame
from test_rc23_receive import FIELD, GW, d1, frame
from vgw_fakes import wait_until

LAT, LON = 32.4321, 35.1234
HOME = (32.08, 34.78)


def build(make_cfg, sub="s8", field=FIELD, **extra):
    c = make_cfg(sub, gateway={"callsign": GW, "latitude": HOME[0], "longitude": HOME[1]}, field={"station": field},
                 security={"auth_required": False}, **extra)
    gw = Gateway(c)
    return gw, create_app(gw)


def on(gw, *names):
    for n in names:
        gw.set_location_switch(n, True, "test")


def test_s8_63_a_station_that_says_no_is_not_shown_from_the_store(make_cfg):
    gw, app = build(make_cfg, telegram={"enabled": True, "mode": "mock", "allowed_users": [1001]}, hddata={"enabled": True, "speed": 0, "partner": FIELD},
                    telemetry={"alerts_enabled": True, "distance_m": 500.0, "cooldown_s": 0})
    with TestClient(app) as c:
        on(gw, "store_history")
        from m17link_hd import objects
        assert gw.rc23.ingest(frame(d1(1, LAT, LON), src=FIELD))["accepted"]
        gw.hddata.session.partner_sends(objects.position(LAT, LON, fix_time=int(time.time())))
        wait_until(lambda: c.get("/api/v1/hddata").json()["received"], timeout=30, what="received")
        gw.db.execute("INSERT INTO live_locations(station_id,chat_id,state,last_lat,last_lon) VALUES(?,?,?,?,?)", (FIELD, 5, "stopped", LAT, LON))

        def seen():
            reports = c.get(f"/api/v1/stations/{FIELD}/telemetry/reports").json()["reports"]
            alerts = c.get("/api/v1/telemetry/alerts").json()["alerts"]
            tg = c.get("/api/v1/telegram").json()["live_entries"]
            return {"reports": any(r["fields"].get("lat") or r["raw"] for r in reports),
                    "alerts": any("distance_m" in a["detail"] for a in alerts),
                    "hddata": any(r["value"].get("latitude") for r in c.get("/api/v1/hddata").json()["received"]),
                    "telegram": any(e["last_lat"] for e in tg)}
        wait_until(lambda: all(seen().values()), timeout=20, what="all four show it, so the check below can fail")
        assert c.patch(f"/api/v1/stations/{FIELD}", json={"allow_location": False}).status_code == 200
        assert seen() == {"reports": False, "alerts": False, "hddata": False, "telegram": False}
        assert gw.db.scalar("SELECT COUNT(*) FROM rc23_reports WHERE raw<>''")            # nothing stored was deleted


@pytest.mark.parametrize("taken_back", ["switch", "station", "chat"])
def test_s8_64_nothing_new_leaves_after_consent_was_taken_back(make_cfg, taken_back):
    """A slow Telegram and several pairs: the pass is long, and consent goes while it runs."""
    stations = [f"4X1A{c}{c}" for c in "ABCDE"]
    gw, _ = build(make_cfg, field="", location={"sharing_enabled": True, "telegram_sources": stations},
                  telegram={"enabled": True, "mode": "mock", "allowed_users": [1001],
                            "routes": [{"chat_id": 5001 + i, "station": s, "forward_location": True} for i, s in enumerate(stations)]})
    for s in stations:
        gw.location.ingest(RxFrame("location", s, "@ALL", location={"lat": LAT, "lon": LON, "fix_time": time.time()},
                                   rx_time=time.time(), simulated=True))
    real, sent = gw.telegram.api.send_location, []

    async def slow(chat, lat, lon, **k):
        sent.append(chat)
        if len(sent) == 1:                                   # consent goes while the first one is on the way
            if taken_back == "switch":
                gw.set_location_switch("external_sharing", False, "test")
            elif taken_back == "station":
                for s in stations:
                    gw.stations.update(s, {"allow_location": False})
            else:
                gw.cfg.telegram.routes.clear()
        return await real(chat, lat, lon, **k)

    gw.telegram.api.send_location = slow
    asyncio.run(gw.live.reconcile())
    assert len(sent) == 1, sent
    gw.db.close()


def test_s8_66_an_exported_backup_leaves_out_the_stations_that_said_no(make_cfg, tmp_path):
    gw, app = build(make_cfg, telegram={"enabled": False})
    other = "4X1NNN"
    with TestClient(app):
        on(gw, "store_history", "export_coordinates")
        for i, s in enumerate((FIELD, other)):
            gw.location.ingest(RxFrame("location", s, "@ALL", location={"lat": LAT + i, "lon": LON, "fix_time": time.time()},
                                       rx_time=time.time(), simulated=True))
        assert gw.rc23.ingest(frame(d1(1, LAT, LON), src=FIELD))["accepted"]
        gw.stations.update(FIELD, {"allow_location": False})

        def read(**kw):
            about = locbackup.write(gw.cfg, gw.db, str(tmp_path / "b.sqlite3"), **kw)
            with sqlite3.connect(tmp_path / "b.sqlite3") as db:
                points = {r[0] for r in db.execute("SELECT station_id FROM positions")}
                reports = db.execute("SELECT fields, raw FROM rc23_reports WHERE src=?", (FIELD,)).fetchall()
            return about, points, any(raw or "32.43" in fields for fields, raw in reports)
        about, points, report = read(include_positions=True)
        assert about["stations_left_out"] == [FIELD] and about["points_left_out"] >= 1 and points == {other} and not report
        about, points, report = read(whole=True)                  # the computer's own copy: a rollback loses nothing
        assert "stations_left_out" not in about and points == {FIELD, other} and report


@pytest.mark.parametrize("store", [False, True])
def test_s8_67_a_distance_told_in_telegram_and_the_bytes_of_a_sent_position(make_cfg, tmp_path, store):
    gw, _ = build(make_cfg, field="", location={"sharing_enabled": True, "telegram_sources": [FIELD]},
                  telegram={"enabled": True, "mode": "mock", "allowed_users": [1001]})
    if store:
        on(gw, "store_history")
    gw.location.ingest(RxFrame("location", FIELD, "@ALL", location={"lat": LAT, "lon": LON, "fix_time": time.time()},
                               rx_time=time.time(), simulated=True))

    def disk() -> bytes:
        return b"".join(p.read_bytes() for p in Path(gw.cfg.gateway.data_dir).glob("gateway.sqlite3*"))

    async def run():
        await gw.telegram._command("/stations", 1001, "t", "user", 1001, {"message_id": 1, "date": time.time()}, "k")
        gw.telegram.enqueue(1001, "location", json.dumps({"lat": LAT, "lon": LON}), ref=FIELD, about=[("location", FIELD)])
        assert " km" in gw.db.one("SELECT body FROM tg_outbox WHERE kind='text'")["body"]
        locbackup.write(gw.cfg, gw.db, str(tmp_path / "out.sqlite3"))        # a copy that says it holds no coordinate
        assert " km".encode() not in (tmp_path / "out.sqlite3").read_bytes()
        for _ in range(5):
            await gw.telegram.flush()
    asyncio.run(run())
    assert {r["state"] for r in gw.db.all("SELECT state FROM tg_outbox")} == {"SENT"}
    assert bool(gw.db.one("SELECT body FROM tg_outbox WHERE kind='text'")["body"]) is store
    if not store:                                            # in the files too, not only in the table, and while it runs
        assert str(LAT).encode() not in disk() and " km".encode() not in disk()
    gw.db.close()


def test_s8_67_a_clock_that_is_behind_does_not_let_old_points_be_removed_by_age(make_cfg, monkeypatch):
    real = time.time
    gw, _ = build(make_cfg, telegram={"enabled": False})
    gw.db.execute("DELETE FROM kv WHERE key LIKE 'location.%'")              # as before the switches
    for i in range(3):
        gw.db.insert("positions", {"station_id": FIELD, "lat": LAT, "lon": LON, "rx_time": real() - 86400 * i - 60,
                                   "source": "v1", "out_of_order": 0, "dedup_key": f"k{i}", "simulated": 1})
    gw.db.close()
    monkeypatch.setattr(time, "time", lambda: real() - 3 * 86400)           # no clock chip: three days behind
    gw, _ = build(make_cfg, telegram={"enabled": False})
    monkeypatch.setattr(time, "time", real)
    assert gw.retention(now=real() + 40 * 86400)["positions"] == 0
    assert gw.db.scalar("SELECT COUNT(*) FROM positions") == 3
    gw.db.close()


# ---- S8-72: rules that no test held ----------------------------------------------------------------------------------

def test_s8_72_the_event_socket_says_nowhere_with_the_display_off_live_and_replayed(make_cfg):
    gw, app = build(make_cfg, telegram={"enabled": False})

    def heard(n):
        gw.location.ingest(RxFrame("location", FIELD, "@ALL", location={"lat": LAT + n * .001, "lon": LON, "fix_time": time.time()},
                                   rx_time=time.time(), simulated=True))

    def read(ws) -> str:                                     # up to the marker that is published after what is looked for
        got = []
        while True:
            got.append(ws.receive_text())
            if "end-of-it" in got[-1]:
                return "".join(got)

    def marker():
        gw.bus.publish("log", {"level": "info", "kind": "test", "message": "end-of-it"})
    with TestClient(app) as c:
        heard(0)
        marker()
        with c.websocket_connect("/api/v1/ws?since=1") as ws:
            assert "32.43" in read(ws)                       # with the display on it is there, so the checks can fail
        gw.set_location_switch("local_display", False, "test")
        with c.websocket_connect("/api/v1/ws?since=1") as ws:
            assert "32.43" not in read(ws)                   # replayed
            heard(1)
            gw.bus.publish("log", {"level": "info", "kind": "test", "message": "end-of-it"})
            live = read(ws)
            assert "position.new" in live and "32.43" not in live


def test_s8_72_the_raw_report_with_the_display_off(make_cfg):
    gw, app = build(make_cfg, telegram={"enabled": False})
    with TestClient(app) as c:
        on(gw, "store_history")
        raw = d1(1, LAT, LON)
        assert gw.rc23.ingest(frame(raw, src=FIELD))["accepted"]
        url = f"/api/v1/stations/{FIELD}/telemetry/reports"
        assert raw.hex() in c.get(url).text
        gw.set_location_switch("local_display", False, "test")
        assert raw.hex() not in c.get(url).text and c.get(url).json()["reports"][0]["raw"] == ""


def test_s8_72_the_live_messages_place_is_not_in_a_backup(make_cfg, tmp_path):
    gw, _ = build(make_cfg, telegram={"enabled": False})
    gw.db.execute("INSERT INTO live_locations(station_id,chat_id,state,last_lat,last_lon) VALUES(?,?,?,?,?)", (FIELD, 5, "live", LAT, LON))
    locbackup.write(gw.cfg, gw.db, str(tmp_path / "b.sqlite3"))
    with sqlite3.connect(tmp_path / "b.sqlite3") as db:
        assert db.execute("SELECT last_lat, last_lon FROM live_locations").fetchall() == [(None, None)]
    gw.db.close()


@pytest.mark.parametrize("store", [False, True])
def test_s8_72_an_alerts_distance_and_latitude_on_disk(make_cfg, store):
    gw, app = build(make_cfg, telegram={"enabled": False}, telemetry={"alerts_enabled": True, "distance_m": 500.0, "cooldown_s": 0})
    with TestClient(app):
        if store:
            on(gw, "store_history")
        assert gw.rc23.ingest(frame(d1(1, LAT, LON), src=FIELD))["accepted"]
        gw.rc23.tick()
        kept = gw.db.one("SELECT value FROM meta WHERE key=?", (gw.rc23._META,))["value"]
        assert '"distance"' in kept
        assert ('"distance_m"' in kept) is store and ('"latitude": 32.43' in kept) is store, kept


@pytest.mark.parametrize("why", ["switch", "station", ""])
def test_s8_72_parts_of_an_hd_position_on_disk(make_cfg, why):
    """A position too short to tell from its parts: while one may not be stored, no part of anything this small is."""
    gw, app = build(make_cfg, telegram={"enabled": False}, hddata={"enabled": True, "speed": 0, "partner": FIELD})
    with TestClient(app):
        if why != "switch":
            on(gw, "store_history")
        if why == "station":
            gw.stations.ensure(FIELD, simulated=True)
            gw.stations.update(FIELD, {"allow_location": False})
        from m17link.bearer import encode_callsign
        store = gw.hddata.session.store
        part = SimpleNamespace(key=(encode_callsign(FIELD), 7, 9), size=26, mcs=1, t=1.0)
        store.partial_add(part, 0, {0: b"half a place"})
        assert store.db.execute("SELECT COUNT(*) FROM partial_frame").fetchone()[0] == (0 if why else 1)


def test_s8_67_an_emptied_position_is_overwritten_however_sqlite_was_built(make_cfg, monkeypatch):
    """Debian's SQLite overwrites what is emptied by itself, others do not (3.55.0): here every new connection starts
    without it, so the gateway's own setting is what is tested."""
    real = sqlite3.connect

    def like_the_other_build(*a, **k):
        conn = real(*a, **k)
        conn.execute("PRAGMA secure_delete=OFF")
        return conn
    monkeypatch.setattr(sqlite3, "connect", like_the_other_build)
    gw, _ = build(make_cfg, telegram={"enabled": False})
    assert gw.db.scalar("PRAGMA secure_delete") == 1
    mark = "32.43211234567"
    gw.db.execute("INSERT INTO tg_outbox(id,chat_id,kind,body,state,created_at,updated_at) VALUES('x',1,'location',?,'SENT',0,0)", (mark * 3,))
    gw.db.checkpoint()
    files = lambda: b"".join(p.read_bytes() for p in Path(gw.cfg.gateway.data_dir).glob("gateway.sqlite3*"))  # noqa: E731
    assert mark.encode() in files()                                  # it is there, so the check below can fail
    gw.db.execute("UPDATE tg_outbox SET body='' WHERE id='x'")
    gw.db.checkpoint()
    assert mark.encode() not in files()
    gw.db.close()


def test_a_policy_file_nested_too_deep_does_not_stop_the_start(make_cfg):
    cfg = make_cfg("deep", gateway={"callsign": GW}, location={"sharing_enabled": True})
    os.makedirs(cfg.gateway.data_dir, exist_ok=True)
    Path(cfg.gateway.data_dir, location_policy.FILE).write_text("[" * 100000)
    gw = Gateway(cfg)
    p = gw.location_policy
    assert not (p.local_display or p.store_history or p.external_sharing or p.export_coordinates)
    gw.db.close()


def test_s8_76_a_point_from_a_clock_far_ahead_does_not_stop_the_removal_of_later_ones(make_cfg):
    def point(gw, key, at):
        gw.db.insert("positions", {"station_id": FIELD, "lat": LAT, "lon": LON, "rx_time": at, "source": "v1",
                                   "out_of_order": 0, "dedup_key": key, "simulated": 1})
    gw, _ = build(make_cfg, telegram={"enabled": False})
    gw.db.execute("DELETE FROM kv WHERE key LIKE 'location.%'")              # as before the switches
    point(gw, "old", time.time() + 3650 * 86400)
    gw.db.close()
    gw, _ = build(make_cfg, telegram={"enabled": False})
    for i in range(5):
        point(gw, f"n{i}", time.time() + 5 + i)
    assert gw.retention(now=time.time() + 400 * 86400)["positions"] == 5     # what is older than the switches stays
    assert [r["dedup_key"] for r in gw.db.all("SELECT dedup_key FROM positions")] == ["old"]
    gw.db.close()


def test_s8_76_the_marks_of_answers_that_are_gone_are_removed(make_cfg):
    gw, _ = build(make_cfg, telegram={"enabled": False})
    gw.db.execute("INSERT INTO tg_outbox(id,chat_id,kind,body,state,created_at,updated_at) VALUES('new',1,'text','','SENT',?,?)",
                  (time.time(), time.time()))
    gw.db.execute("INSERT INTO tg_outbox(id,chat_id,kind,body,state,created_at,updated_at) VALUES('old',1,'text','','SENT',0,0)")
    for i in ("new", "old", "never"):
        gw.db.kv_set(f"tgpos:{i}", True)
    gw.retention()
    assert [r["key"] for r in gw.db.all("SELECT key FROM kv WHERE key LIKE 'tgpos:%'")] == ["tgpos:new"]
    gw.db.close()
