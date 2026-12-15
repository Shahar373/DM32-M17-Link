# SPDX-License-Identifier: MIT
"""Phase 16 integration requests from the Home Station (docs/home-station/INTEGRATION_REQUESTS.md), gateway side.

IR-1 explicit UNCERTAIN state (no duplicate Telegram delivery after an interrupted send; no exactly-once claim)
IR-2 token expiry and revocation that takes effect while the PBKDF2 result is cached
IR-3 Host / Origin allow-list (HTTP 421 / 403, WebSocket 4403)
IR-4 stable message paging when timestamps repeat
Everything runs against the simulated radio and the OFFLINE Telegram mock.
"""
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from .conftest import Harness, make_cfg
from m17link_gateway import auth as A
from m17link_gateway import config as C
from m17link_gateway import db as D
from m17link_gateway.app import Gateway
from m17link_gateway.core import UNCERTAIN, Conflict, wait_until
from m17link_gateway.telegram import MockTelegramApi
from m17link_gateway.web.server import create_app, decode_cursor, encode_cursor, host_of

WSH = {"host": "127.0.0.1"}     # the WebSocket test client says Host: testserver; the gateway checks it (IR-3)

ADMIN = 1001
BASE = "http://127.0.0.1"


def H(tok, **extra):
    return {"Authorization": f"Bearer {tok}", **extra}


# ---- IR-1 -----------------------------------------------------------------------------------------------------------
@pytest.fixture
def tg(tmp_path):
    cfg = make_cfg(tmp_path, telegram={"enabled": True, "mode": "mock", "admins": [ADMIN], "notify_users": [ADMIN]})
    api = MockTelegramApi()
    gw = Gateway(cfg, telegram_api=api, start=False)
    yield gw, api
    gw.stop()


def pump(gw, fn, t=6):
    return wait_until(fn, t, step=gw.core.step, interval=0.002)


def test_lost_reply_becomes_uncertain_and_is_not_resent(tg):
    gw, api = tg
    core = gw.core
    assert pump(gw, lambda: core.radio.connected)
    api.lose_replies = 1
    with core.lock:
        core.sim.station("4X1AAA").send("4X1GW", "maybe it arrived")
    assert pump(gw, lambda: any(m["state"] == UNCERTAIN for m in core.list_messages(channel="telegram")))
    m = core.list_messages(channel="telegram")[0]
    assert "may" in m["detail"]
    sends = len([s for s in api.sent if "maybe it arrived" in s["text"]])
    assert sends == 1
    # time passes, the pump keeps running: nothing sends it again by itself
    gw.telegram._next_send = 0
    for _ in range(200):
        core.step()
    assert len([s for s in api.sent if "maybe it arrived" in s["text"]]) == 1
    assert core.get_message(m["id"])["state"] == UNCERTAIN
    assert core.db.scalar("SELECT COUNT(*) FROM message_queue WHERE message_id = ?", (m["id"],)) == 0
    assert core.db.scalar("SELECT COUNT(*) FROM audit_events WHERE target = ? AND data LIKE '%UNCERTAIN%'",
                          (m["id"],)) == 1
    # the operator looked in Telegram: it did arrive
    out = core.confirm_sent(m["id"], "web:op")
    assert out["state"] == "SENT" and "not by Telegram" in out["detail"]
    with pytest.raises(Conflict):
        core.confirm_sent(m["id"], "web:op")


def test_uncertain_operator_resend_and_dismiss(tg):
    gw, api = tg
    core = gw.core
    assert pump(gw, lambda: core.radio.connected)
    api.lose_replies = 2
    with core.lock:
        core.sim.station("4X1AAA").send("4X1GW", "first")
        core.sim.station("4X1BBB").send("4X1GW", "second")
    assert pump(gw, lambda: sum(m["state"] == UNCERTAIN for m in core.list_messages(channel="telegram")) == 2)
    first = [m for m in core.list_messages(channel="telegram") if "first" in m["text"]][0]
    second = [m for m in core.list_messages(channel="telegram") if "second" in m["text"]][0]
    core.retry(first["id"], "web:op")                 # an explicit, audited re-send (may duplicate: documented)
    gw.telegram._next_send = 0
    assert pump(gw, lambda: core.get_message(first["id"])["state"] == "SENT")
    assert core.cancel(second["id"], "web:op")["state"] == "CANCELLED"


def test_restart_during_telegram_send_is_uncertain_not_requeued(tmp_path):
    h = Harness(tmp_path, telegram={"enabled": True, "mode": "mock", "admins": [ADMIN]})
    try:
        h.connected()
        m, _ = h.core.submit_message("web", "op", "telegram", str(ADMIN), "in flight at the crash", actor="t")
        mid = m["id"]
        # simulate the crash point: the send was handed over, the answer never recorded
        h.core.db.execute("UPDATE messages SET state = 'SUBMITTED' WHERE id = ?", (mid,))
        h.core.db.execute("DELETE FROM message_queue WHERE message_id = ?", (mid,))
        core = h.restart()
        msg = core.get_message(mid)
        assert msg["state"] == UNCERTAIN and "may or may not" in msg["detail"]
        assert core.db.scalar("SELECT COUNT(*) FROM message_queue WHERE message_id = ?", (mid,)) == 0
        ev = core.db.query("SELECT * FROM system_events WHERE kind = 'recovery'")
        assert any("Telegram" in e["text"] for e in ev)
    finally:
        h.close()


def test_confirm_sent_api(tmp_path):
    cfg = make_cfg(tmp_path, telegram={"enabled": True, "mode": "mock", "admins": [ADMIN]},
                   api={"rate_limit_per_min": 1000})
    api = MockTelegramApi()
    gw = Gateway(cfg, telegram_api=api, start=False)
    try:
        op, viewer = A.create_token(gw.db, "op", "operator"), A.create_token(gw.db, "v", "viewer")
        c = TestClient(create_app(gw), base_url=BASE)
        api.lose_replies = 1
        assert pump(gw, lambda: gw.core.radio.connected)
        with gw.core.lock:
            gw.core.sim.station("4X1AAA").send("4X1GW", "api")
        assert pump(gw, lambda: any(m["state"] == UNCERTAIN for m in gw.core.list_messages(channel="telegram")))
        mid = gw.core.list_messages(channel="telegram")[0]["id"]
        r = c.get("/api/v1/messages?state=UNCERTAIN", headers=H(viewer))
        assert r.status_code == 200 and [m["id"] for m in r.json()["items"]] == [mid]
        assert c.post(f"/api/v1/messages/{mid}/confirm-sent", headers=H(viewer)).status_code == 403
        r = c.post(f"/api/v1/messages/{mid}/confirm-sent", headers=H(op))
        assert r.status_code == 200 and r.json()["state"] == "SENT"
        assert c.post(f"/api/v1/messages/{mid}/confirm-sent", headers=H(op)).status_code == 409
        c.close()
    finally:
        gw.stop()


# ---- IR-2 -----------------------------------------------------------------------------------------------------------
@pytest.fixture
def api_env(tmp_path):
    cfg = make_cfg(tmp_path, api={"rate_limit_per_min": 1000})
    gw = Gateway(cfg)
    c = TestClient(create_app(gw), base_url=BASE)
    yield gw, c
    c.close()
    gw.stop()


def test_token_expiry(api_env):
    gw, c = api_env
    tok = A.create_token(gw.db, "short", "viewer", ttl_days=1)
    assert c.get("/api/v1/status", headers=H(tok)).status_code == 200      # now cached
    past = A._iso(dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1))
    gw.db.execute("UPDATE api_tokens SET expires_at = ? WHERE prefix = ?", (past, tok.split("_")[1]))
    r = c.get("/api/v1/status", headers=H(tok))
    assert r.status_code == 401 and "expired" in r.json()["error"]["message"]


def test_revocation_applies_while_cached(api_env):
    gw, c = api_env
    tok = A.create_token(gw.db, "rev", "viewer")
    assert c.get("/api/v1/status", headers=H(tok)).status_code == 200
    A.revoke(gw.db, tok.split("_")[1])            # as `token revoke` from another process would
    assert c.get("/api/v1/status", headers=H(tok)).status_code == 401


def test_ttl_limits_and_legacy_tokens(tmp_path):
    db = D.Database(str(tmp_path / "t.sqlite3"))
    db.migrate()
    with pytest.raises(A.AuthError):
        A.create_token(db, "x", "viewer", ttl_days=400, max_ttl_days=365)
    with pytest.raises(A.AuthError):
        A.create_token(db, "x", "viewer", ttl_days=-1)
    tok = A.create_token(db, "x", "viewer", ttl_days=30, max_ttl_days=365)
    row = db.one("SELECT expires_at FROM api_tokens WHERE prefix = ?", (tok.split("_")[1],))
    left = dt.datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")) - dt.datetime.now(dt.timezone.utc)
    assert dt.timedelta(days=29) < left <= dt.timedelta(days=30)
    # no ttl after the upgrade: an explicit operator choice ([api] token_ttl_days = 0), not a legacy token (K12)
    legacy = A.create_token(db, "old", "viewer")
    assert A.TokenCache(db).check(legacy, 0.0)["name"] == "old"
    assert [(t["expires_at"], t["legacy_grace"]) for t in A.list_tokens(db) if t["name"] == "old"] == [(None, 0)]
    db.close()


def test_schema_v2_database_migrates_and_keeps_tokens(tmp_path):
    import os
    import secrets
    import sqlite3
    path = str(tmp_path / "old.sqlite3")
    raw = sqlite3.connect(path)              # a database as a Phase 10-15 gateway left it (schema v2)
    for n, sql in D.MIGRATIONS:
        if n <= 2:
            for stmt in D._split(sql):
                raw.execute(stmt)
            raw.execute(f"PRAGMA user_version = {n}")
    tok = f"m17gw_abcd1234_{secrets.token_urlsafe(24)}"
    salt = os.urandom(16)
    raw.execute("INSERT INTO users (id, name, role, created_at) VALUES ('u1', 'legacy', 'viewer', '2025-01-01')")
    raw.execute("INSERT INTO api_tokens (id, user_id, salt, hash, prefix, created_at) VALUES (?,?,?,?,?,?)",
                ("t1", "u1", salt, A._hash(tok, salt), "abcd1234", "2025-01-01"))
    raw.commit()
    raw.close()
    db = D.Database(path)                    # opening migrates to the current schema
    assert db.version() == D.SCHEMA_VERSION == 5
    # Phase 16.2 K12: still valid, but no longer without limit: the upgrade gave it a grace deadline
    assert A.TokenCache(db).check(tok, 0.0)["role"] == "viewer"
    row = db.one("SELECT expires_at, legacy_grace FROM api_tokens WHERE prefix = 'abcd1234'")
    assert row["legacy_grace"] == 1 and row["expires_at"] is not None
    db.close()


def test_websocket_closes_when_token_revoked(api_env):
    gw, c = api_env
    tok = A.create_token(gw.db, "ws", "viewer")
    with c.websocket_connect("/api/v1/ws", headers=WSH) as ws:
        ws.send_json({"type": "auth", "token": tok})
        assert ws.receive_json()["type"] == "hello"
    A.revoke(gw.db, tok.split("_")[1])
    from starlette.websockets import WebSocketDisconnect
    with c.websocket_connect("/api/v1/ws", headers=WSH) as ws:
        ws.send_json({"type": "auth", "token": tok})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401


def test_config_validation():
    with pytest.raises(C.ConfigError):
        C.from_dict({"api": {"allowed_hosts": ["*"]}})
    with pytest.raises(C.ConfigError):
        C.from_dict({"api": {"allowed_hosts": ["localhost"]}})          # bind 127.0.0.1 not in the list
    with pytest.raises(C.ConfigError):
        C.from_dict({"api": {"token_ttl_days": 500}})
    assert C.from_dict({"api": {"token_ttl_days": 0}}).api.token_ttl_days == 0
    assert "allowed_hosts" in C.EXAMPLE


# ---- IR-3 -----------------------------------------------------------------------------------------------------------
def test_host_and_origin_allow_list(api_env):
    gw, c = api_env
    tok = A.create_token(gw.db, "h", "viewer")
    assert c.get("/api/v1/status", headers=H(tok)).status_code == 200
    r = c.get("/api/v1/status", headers=H(tok, host="evil.example"))
    assert r.status_code == 421 and r.json()["error"]["code"] == "bad_host"
    r = c.get("/api/v1/status", headers=H(tok, origin="http://evil.example"))
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_origin"
    assert c.get("/api/v1/status", headers=H(tok, origin="null")).status_code == 403
    assert c.get("/api/v1/status", headers=H(tok, origin="http://localhost:8017")).status_code == 200
    assert c.get("/api/v1/status", headers=H(tok, host="[::1]:8017")).status_code == 200
    assert c.get("/", headers={"host": "rebind.example"}).status_code == 421
    from starlette.websockets import WebSocketDisconnect
    for bad in ({**WSH, "origin": "http://evil.example"}, {"host": "evil.example"}):
        with c.websocket_connect("/api/v1/ws", headers=bad) as ws:
            with pytest.raises(WebSocketDisconnect) as e:
                ws.receive_json()
            assert e.value.code == 4403


def test_host_of():
    assert host_of("LOCALHOST:8017") == "localhost"
    assert host_of("[::1]:8017") == "::1"
    assert host_of("http://127.0.0.1:8017/x") == "127.0.0.1"
    assert host_of("::1") == "::1"


# ---- IR-4 -----------------------------------------------------------------------------------------------------------
def test_paging_with_identical_timestamps(api_env):
    gw, c = api_env
    tok = A.create_token(gw.db, "p", "viewer")
    same = "2026-01-01T00:00:00.000Z"
    ids = []
    for i in range(23):
        m, _ = gw.core.submit_message("web", "op", "radio", "4X1AAA", f"m{i}", actor="t")
        ids.append(m["id"])
    gw.db.execute("UPDATE messages SET created_at = ?", (same,))
    got, cursor, pages = [], None, 0
    while True:
        r = c.get("/api/v1/messages", params={"limit": 5, **({"cursor": cursor} if cursor else {})}, headers=H(tok))
        assert r.status_code == 200
        body = r.json()
        got += [m["id"] for m in body["items"]]
        pages += 1
        cursor = body["next_cursor"]
        if not cursor:
            break
        assert pages < 20
    assert len(got) == len(set(got)) == 23 and set(got) == set(ids)
    assert got == sorted(got, reverse=True)               # deterministic: (created_at, id) descending
    # a legacy `before` page skips the shared millisecond: the reason for IR-4
    legacy = c.get("/api/v1/messages", params={"limit": 5, "before": same}, headers=H(tok)).json()
    assert legacy["items"] == []
    assert c.get("/api/v1/messages", params={"cursor": "not-a-cursor"}, headers=H(tok)).status_code == 422


def test_cursor_roundtrip():
    cur = encode_cursor("2026-01-01T00:00:00.000Z", "abc|def")
    assert decode_cursor(cur) == ("2026-01-01T00:00:00.000Z", "abc|def")
    assert "=" not in cur and "/" not in cur


def test_db_has_expires_column(tmp_path):
    db = D.Database(str(tmp_path / "c.sqlite3"))
    db.migrate()
    cols = [r[1] for r in db.conn.execute("PRAGMA table_info(api_tokens)")]
    assert "expires_at" in cols
    db.close()


# ---- Phase 16D: a contact's position carries the time it was received ----------------------------------------------
def test_contact_location_v1_uses_the_report_time(tmp_path):
    import time
    from m17link import vdata as V
    from m17link.messenger import Contact, Messenger
    m = Messenger("4X1GW", history=None, clock=lambda: 1_800_000_000.0)
    m._heard("4X1AAA", V.Message.location(-0.5, 34.75, id=3))          # the -1..0 band keeps its sign
    c = m._contact("4X1AAA")
    assert c.loc_heard == 1_800_000_000.0 and c.lat < 0
    h = Harness(tmp_path)
    try:
        h.core._on_station(Contact("4X1BBB", battery_pct=255))           # heard, no position: no location
        assert h.core.contacts()[0]["location_v1"] is None
        t = time.time() - 3600
        h.core._on_station(Contact("4X1BBB", lat=31.5, lon=34.8, loc_heard=t, battery_pct=255))
        h.core._on_station(Contact("4X1BBB", lat=31.5, lon=34.8, loc_heard=t, battery_pct=80))   # a later battery report
        ev = [c for c in h.core.contacts() if c["callsign"] == "4X1BBB"][0]["location_v1"]
        assert ev["schema_version"] == "m17link.location.v1" and ev["fix_time_utc"] is None
        assert ev["received_time_utc"].startswith(dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H"))
        assert ev["consent_state"] == "shared"
    finally:
        h.close()
