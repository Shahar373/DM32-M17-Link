# SPDX-License-Identifier: MIT
"""REST API, WebSocket and the dashboard's static files, against a simulated gateway."""
import pytest
from fastapi.testclient import TestClient

from .conftest import make_cfg
from m17link_gateway import auth as A
from m17link_gateway.app import Gateway
from m17link_gateway.core import wait_until
from m17link_gateway.web.server import create_app

WSH = {"host": "127.0.0.1"}     # the WebSocket test client says Host: testserver; the gateway checks it (IR-3)


@pytest.fixture
def env(tmp_path):
    cfg = make_cfg(tmp_path, telegram={"enabled": True, "mode": "mock", "admins": [1001], "allowed_users": [1002]},
                   api={"rate_limit_per_min": 1000})
    gw = Gateway(cfg)
    toks = {r: A.create_token(gw.db, f"u-{r}", r) for r in A.ROLES}
    client = TestClient(create_app(gw), base_url="http://127.0.0.1")
    yield gw, client, toks
    client.close()
    gw.stop()


def H(tok, **extra):
    return {"Authorization": f"Bearer {tok}", **extra}


def test_auth_required_and_structured_errors(env):
    gw, c, toks = env
    r = c.get("/api/v1/status")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert c.get("/api/v1/status", headers=H("m17gw_dead_beef")).status_code == 401
    r = c.get("/api/v1/status", headers=H(toks["viewer"]))
    assert r.status_code == 200 and r.json()["gateway"]["simulated"] is True
    r = c.post("/api/v1/messages", json={"to": "4X1AAA", "text": "x"}, headers=H(toks["viewer"]))
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    r = c.get("/api/v1/messages/nope", headers=H(toks["viewer"]))
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = c.post("/api/v1/messages", json={"to": "4X1AAA"}, headers=H(toks["operator"]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    assert c.get("/api/v1/messages?state=BOGUS", headers=H(toks["viewer"])).status_code == 422


def test_revoked_token(env):
    gw, c, toks = env
    A.revoke(gw.db, toks["viewer"].split("_")[1])
    c.app.state.gw  # same app; the cache keeps a verified token for a minute: a new client gets a new cache
    c2 = TestClient(create_app(gw), base_url="http://127.0.0.1")
    assert c2.get("/api/v1/status", headers=H(toks["viewer"])).status_code == 401


def test_post_message_idempotency_and_flow(env):
    gw, c, toks = env
    body = {"to": "4X1AAA", "text": "שלום מהדשבורד"}
    r1 = c.post("/api/v1/messages", json=body, headers=H(toks["operator"], **{"Idempotency-Key": "abc"}))
    r2 = c.post("/api/v1/messages", json=body, headers=H(toks["operator"], **{"Idempotency-Key": "abc"}))
    assert r1.status_code == 201 and r2.status_code == 200 and r1.json()["id"] == r2.json()["id"]
    mid = r1.json()["id"]
    assert wait_until(lambda: gw.core.get_message(mid)["state"] == "WAITING_FOR_AUTHORIZATION", 5)
    r = c.post(f"/api/v1/messages/{mid}/authorize", headers=H(toks["operator"]))
    assert r.status_code == 200 and r.json()["authorized_by"] == "api:u-operator"
    c.post("/api/v1/radio/request-arm", headers=H(toks["operator"]))
    assert wait_until(lambda: gw.core.sim.gateway_radio.arm_pending, 5)
    assert c.post("/api/v1/sim/operator/confirm", headers=H(toks["operator"])).json()["confirmed"]
    assert wait_until(lambda: gw.core.get_message(mid)["state"] == "DELIVERED", 8)
    d = c.get(f"/api/v1/messages/{mid}", headers=H(toks["viewer"])).json()
    assert d["receipts"] and d["attempts_log"][0]["result"] == "sent" and d["audit"]
    assert c.post(f"/api/v1/messages/{mid}/cancel", headers=H(toks["operator"])).status_code == 409
    q = c.get("/api/v1/messages?q=שלום&limit=1", headers=H(toks["viewer"])).json()
    assert q["items"][0]["id"] == mid


def test_too_long_and_queue_full_status(env):
    gw, c, toks = env
    r = c.post("/api/v1/messages", json={"to": "4X1AAA", "text": "א" * 50}, headers=H(toks["operator"]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "too_long"
    gw.cfg.messages.per_destination_limit = 1
    c.post("/api/v1/messages", json={"to": "4X1BBB", "text": "1"}, headers=H(toks["operator"]))
    r = c.post("/api/v1/messages", json={"to": "4X1BBB", "text": "2"}, headers=H(toks["operator"]))
    assert r.status_code == 429 and r.json()["error"]["code"] == "queue_full"


def test_read_endpoints(env):
    gw, c, toks = env
    with gw.core.lock:
        gw.core.sim.station("4X1AAA").send("4X1GW", "hello gateway")
    assert wait_until(lambda: gw.core.list_messages(direction="in"), 5)
    for path in ("/status", "/health", "/radio", "/devices", "/contacts", "/messages", "/conversations", "/queue",
                 "/transfers", "/voice", "/metrics", "/events", "/events?kind=radio", "/telegram", "/settings",
                 "/link/4X1AAA", "/sim"):
        r = c.get("/api/v1" + path, headers=H(toks["operator"]))
        assert r.status_code == 200, (path, r.text)
    assert c.get("/api/v1/events?kind=audit", headers=H(toks["viewer"])).status_code == 403
    s = c.get("/api/v1/settings", headers=H(toks["viewer"])).json()
    assert s["tokens"] is None and "token_file" not in s["config"]["telegram"]
    s = c.get("/api/v1/settings", headers=H(toks["admin"])).json()
    assert all("hash" not in t and "salt" not in t for t in s["tokens"])
    d = c.get("/api/v1/devices", headers=H(toks["viewer"])).json()
    assert all("online" not in x for x in d["stations"])


def test_rate_limit(tmp_path):
    cfg = make_cfg(tmp_path, api={"rate_limit_per_min": 5})
    gw = Gateway(cfg)
    try:
        tok = A.create_token(gw.db, "x", "viewer")
        c = TestClient(create_app(gw), base_url="http://127.0.0.1")
        codes = [c.get("/api/v1/queue", headers=H(tok)).status_code for _ in range(7)]
        assert codes[:5] == [200] * 5 and codes[5] == 429
    finally:
        gw.stop()


def test_websocket_auth_events_and_resync(env):
    gw, c, toks = env
    with pytest.raises(Exception):
        with c.websocket_connect("/api/v1/ws", headers=WSH) as ws:
            ws.send_json({"type": "auth", "token": "m17gw_x_y"})
            ws.receive_json()
            ws.receive_json()
    with c.websocket_connect("/api/v1/ws", headers=WSH) as ws:
        ws.send_json({"type": "auth", "token": toks["viewer"]})
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["simulated"] is True
        seq0 = hello["seq"]
        gw.core.submit_message("web", "op", "radio", "4X1AAA", "ws test", actor="t")
        names = set()
        for _ in range(10):
            m = ws.receive_json()
            if m["type"] == "event":
                names.add(m["event"])
                if "message.queued" in names:
                    break
        assert "message.queued" in names
    # reconnect: what was missed comes back from the ring
    gw.core.submit_message("web", "op", "radio", "4X1AAA", "while away", actor="t")
    with c.websocket_connect("/api/v1/ws", headers=WSH) as ws:
        ws.send_json({"type": "auth", "token": toks["viewer"], "since": seq0})
        ws.receive_json()
        got = [ws.receive_json() for _ in range(3)]
        assert all(g["type"] == "event" and g["seq"] > seq0 for g in got)
    # a client too far behind is told to reload
    for i in range(1100):
        gw.core.bus.publish("test.flood", {"i": i})
    with c.websocket_connect("/api/v1/ws", headers=WSH) as ws:
        ws.send_json({"type": "auth", "token": toks["viewer"], "since": 1})
        ws.receive_json()
        assert ws.receive_json()["type"] == "resync"


def test_dashboard_static_and_headers(env):
    gw, c, toks = env
    r = c.get("/")
    assert r.status_code == 200 and "M17Link Gateway" in r.text and "cdn" not in r.text.lower()
    assert "default-src 'self'" in r.headers["content-security-policy"]
    for f in ("app.js", "app.css", "i18n.js"):
        assert c.get("/static/" + f).status_code == 200
    assert c.get("/static/../core.py").status_code == 404
    assert c.get("/api/v1/openapi.json").status_code == 200


def test_voice_transfer_and_qr_routes(env):
    gw, c, toks = env
    if not gw.voice.available:
        pytest.skip("libcodec2 not available")
    op, ad, vw = H(toks["operator"]), H(toks["admin"]), H(toks["viewer"])
    e = c.get("/api/v1/voice/estimate?codec=1600&seconds=30", headers=vw).json()
    assert e["container_bytes"] == 24 + 30 * 200 and e["fragments"] >= 1
    r = c.post("/api/v1/voice/synthetic?to=4X1AAA&codec=3200&seconds=5", headers=op)
    assert r.status_code == 201, r.text
    vid, tid = r.json()["id"], r.json()["transfer"]["id"]
    assert c.post("/api/v1/voice/synthetic?to=4X1AAA&seconds=7", headers=op).status_code == 422
    assert c.post("/api/v1/voice/synthetic?to=4X1AAA&seconds=5", headers=vw).status_code == 403
    w = c.get(f"/api/v1/voice/{vid}/wav", headers=vw)
    assert w.status_code == 200 and w.content[:4] == b"RIFF"
    assert c.get(f"/api/v1/voice/{vid}/vmsg", headers=vw).content[:4] == b"VMSG"
    assert c.get("/api/v1/voice/nope/wav", headers=vw).status_code == 404
    bad = c.post("/api/v1/voice?to=4X1AAA", content=b"not a wav", headers=dict(op, **{"Content-Type": "audio/wav"}))
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_voice"
    assert c.post(f"/api/v1/transfers/{tid}/authorize", headers=op).json()["state"] == "waiting_radio"
    assert c.post(f"/api/v1/transfers/{tid}/cancel", headers=op).json()["state"] == "cancelled"
    assert c.post(f"/api/v1/transfers/{tid}/cancel", headers=op).status_code == 409
    f = c.post("/api/v1/transfers?to=4X1BBB&name=../../x.txt", content=b"hello", headers=op)
    assert f.status_code == 201 and f.json()["name"] == "x.txt" and "path" not in f.json()
    big = c.post("/api/v1/transfers?to=4X1BBB&name=a", content=b"x" * (256 * 1024 + 1), headers=op)
    assert big.status_code == 413
    # quick replies: viewers read, admins change; nothing written without confirm
    assert c.post("/api/v1/qr/profiles", json={"name": "p", "replies": ["a"]}, headers=op).status_code == 403
    p = c.post("/api/v1/qr/profiles", json={"name": "p", "replies": ["שלום", "73"]}, headers=ad).json()["profile"]
    cmp = c.get(f"/api/v1/qr/profiles/{p['id']}/compare", headers=vw).json()
    assert not cmp["identical"]
    r = c.post(f"/api/v1/qr/profiles/{p['id']}/restore", headers=ad,
               json={"confirm": False, "expect_sha256": p["sha256"], "radio_sha256": cmp["radio"]["sha256"]})
    assert r.status_code == 422
    r = c.post(f"/api/v1/qr/profiles/{p['id']}/restore", headers=ad,
               json={"confirm": True, "expect_sha256": p["sha256"], "radio_sha256": cmp["radio"]["sha256"]})
    assert r.status_code == 200 and r.json()["verified"]
    ex = c.get(f"/api/v1/qr/profiles/{p['id']}/export", headers=vw)
    assert ex.status_code == 200 and "שלום" in ex.text


def test_oversized_body_refused_before_auth(env):
    gw, c, toks = env
    big = b'{"to": "4X1AAA", "text": "' + b"x" * 200_000 + b'"}'
    r = c.post("/api/v1/messages", content=big, headers={"Content-Type": "application/json"})   # no token
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"

    def chunks():                                   # no Content-Length: counted while it streams
        for _ in range(20):
            yield b"x" * 10_000
    r = c.post("/api/v1/messages", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    # ordinary requests and the upload routes' own limits are untouched
    r = c.post("/api/v1/messages", json={"to": "4X1AAA", "text": "small"}, headers=H(toks["operator"]))
    assert r.status_code == 201
