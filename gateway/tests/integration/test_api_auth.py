# SPDX-License-Identifier: MIT
"""API authentication and authorisation (security.auth_required = true) through the real FastAPI application.

Covers: 401 without login; /health is public and says nothing beyond up/down; login with an admin token sets an
HttpOnly session cookie and returns the CSRF value; a cookie POST without X-CSRF-Token -> 403, with it -> 201; a
viewer -> 403 on POST but can read; a bearer token works without CSRF; a wrong token -> 401; logout; the login
rate limit -> 429; the WebSocket refuses unauthenticated clients.
"""
from __future__ import annotations

import pytest
from conftest import tokens_for
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

SEND = {"station": "4X1ABC", "text": "שלום"}


@pytest.fixture
def secured(sim_app):
    gw, app = sim_app("auth", security={"auth_required": True, "login_attempts_per_min": 5})
    ts = tokens_for(gw)
    admin, viewer = ts.create("alice", "admin"), ts.create("victor", "viewer")
    with TestClient(app) as c:
        yield gw, app, c, admin, viewer


def test_unauthenticated_requests_refused(secured):
    gw, app, c, admin, viewer = secured
    for path in ("/api/v1/status", "/api/v1/messages", "/api/v1/radio", "/api/v1/positions",
                 "/api/v1/diagnostics/export", "/api/v1/telegram"):
        r = c.get(path)
        assert r.status_code == 401, path
        assert r.json()["error"] == "unauthorized"
    assert c.post("/api/v1/messages", json=SEND).status_code == 401
    assert c.post("/api/v1/radio/arm").status_code == 401


def test_health_is_public_and_minimal(secured):
    gw, app, c, admin, viewer = secured
    r = c.get("/api/v1/health")
    assert r.status_code == 200
    assert set(r.json()) == {"ok", "version", "uptime_s"} and r.json()["ok"] is True
    assert r.headers["x-frame-options"] == "DENY" and "default-src 'self'" in r.headers["content-security-policy"]


def test_cookie_login_and_csrf(secured):
    gw, app, c, admin, viewer = secured
    r = c.post("/api/v1/auth/login", json={"token": admin})
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == "admin" and body["name"] == "alice" and body["csrf"]
    sc = r.headers["set-cookie"]
    assert "m17gw_session=" in sc and "HttpOnly" in sc and "samesite=strict" in sc.lower()
    assert admin not in sc
    assert c.get("/api/v1/status").status_code == 200
    me = c.get("/api/v1/auth/me").json()
    assert me["role"] == "admin" and me["auth_required"] is True
    r = c.post("/api/v1/messages", json=SEND)
    assert r.status_code == 403 and r.json()["error"] == "csrf"
    r = c.post("/api/v1/messages", json=SEND, headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403
    r = c.post("/api/v1/messages", json=SEND, headers={"X-CSRF-Token": body["csrf"]})
    assert r.status_code == 201 and r.json()["author"] == "alice"
    assert c.post("/api/v1/auth/logout").status_code == 200
    c.cookies.clear()
    assert c.get("/api/v1/status").status_code == 401


def test_viewer_cannot_change_anything(secured):
    gw, app, c, admin, viewer = secured
    v = TestClient(app)              # a second browser (no context manager: the gateway is already running)
    r = v.post("/api/v1/auth/login", json={"token": viewer})
    csrf = r.json()["csrf"]
    assert v.get("/api/v1/messages").status_code == 200
    h = {"X-CSRF-Token": csrf}
    for method, path, kw in [("post", "/api/v1/messages", {"json": SEND}), ("post", "/api/v1/radio/arm", {}),
                             ("post", "/api/v1/radio/inhibit?on=false", {}),
                             ("post", "/api/v1/autonomy/start", {"json": {"hours": 1, "terms_digest": "x",
                                                                         "confirm": "GW1TST"}}),
                             ("post", "/api/v1/settings", {"json": {"location_sharing": True}}),
                             ("post", "/api/v1/sim", {"json": {"action": "link", "value": 0}})]:
        r = getattr(v, method)(path, headers=h, **kw)
        assert r.status_code == 403, path
        assert r.json()["error"] == "forbidden"
    assert gw.db.scalar("SELECT COUNT(*) FROM messages") == 0
    assert gw.cfg.location.sharing_enabled is False


def test_viewer_may_stop_but_not_resume(secured):
    """G16 policy: stopping (inhibit on, ending an autonomous session) is open to every signed-in user, with the
    CSRF token; clearing the inhibit stays administrators only (checked above)."""
    gw, app, c, admin, viewer = secured
    v = TestClient(app)
    csrf = v.post("/api/v1/auth/login", json={"token": viewer}).json()["csrf"]
    assert v.post("/api/v1/radio/inhibit?on=true").status_code == 403          # no CSRF token
    assert gw.gate.inhibited is False
    r = v.post("/api/v1/radio/inhibit?on=true", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and gw.gate.inhibited is True
    r = v.post("/api/v1/radio/inhibit?on=false", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 403 and gw.gate.inhibited is True
    assert v.post("/api/v1/autonomy/stop", headers={"X-CSRF-Token": csrf}).status_code == 200


def test_bearer_token_without_csrf(secured):
    gw, app, c, admin, viewer = secured
    c.cookies.clear()
    r = c.post("/api/v1/messages", json=SEND, headers={"Authorization": f"Bearer {admin}"})
    assert r.status_code == 201
    r = c.post("/api/v1/messages", json=SEND, headers={"Authorization": f"Bearer {viewer}"})
    assert r.status_code == 403
    r = c.get("/api/v1/status", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401


def test_wrong_token_and_login_rate_limit(secured):
    gw, app, c, admin, viewer = secured
    codes = [c.post("/api/v1/auth/login", json={"token": f"bad-{i}"}).status_code for i in range(5)]
    assert codes == [401] * 5
    r = c.post("/api/v1/auth/login", json={"token": admin})            # even a right token, once limited
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"
    ev = gw.db.all("SELECT message FROM events WHERE kind='auth'")
    assert sum("failed login" in e["message"] for e in ev) == 5
    assert all(admin not in e["message"] for e in ev)


def test_websocket_requires_auth(secured):
    gw, app, c, admin, viewer = secured
    c.cookies.clear()
    with pytest.raises(WebSocketDisconnect) as ei:
        with c.websocket_connect("/api/v1/ws") as ws:
            ws.receive_json()
    assert ei.value.code == 4401
    with c.websocket_connect("/api/v1/ws", headers={"Authorization": f"Bearer {viewer}"}) as ws:
        assert ws.receive_json()["type"] == "hello"


def test_revoked_token_stops_working(secured):
    gw, app, c, admin, viewer = secured
    c.cookies.clear()
    h = {"Authorization": f"Bearer {viewer}"}
    assert c.get("/api/v1/status", headers=h).status_code == 200
    tokens_for(gw).revoke("victor")
    assert c.get("/api/v1/status", headers=h).status_code == 401
