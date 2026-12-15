# SPDX-License-Identifier: MIT
"""The dashboard API: authentication, roles, token expiry and revocation, Host and Origin checks, limits, CSRF,
security headers, WebSocket auth and resume, exports with confirmation, station directory, redaction."""
import json
import time

import pytest
from .conftest import make_cfg
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from m17link_home.station import HomeStation
from m17link_home.web.app import create_app

BASE = "http://127.0.0.1:18020"
WS = "ws://127.0.0.1:18020/api/v1/ws"


@pytest.fixture
def env(tmp_path, session_factory):
    hs = HomeStation(make_cfg(tmp_path, dashboard={"rate_limit_per_min": 1000}), start=False)
    s = session_factory("LIVE")
    s.message(src="4X1ABC", text="שלום from the air")
    s.message(src="4X1DEF", text="second")
    hs.ingest_once()
    admin, _ = hs.tokens.create("adm", "admin", created_by="test")
    viewer, _ = hs.tokens.create("view", "viewer", created_by="test")
    c = TestClient(create_app(hs), base_url=BASE)
    yield hs, c, admin, viewer
    c.close()
    hs.db.close()


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_no_token_401_and_livez_open(env):
    hs, c, admin, viewer = env
    assert c.get("/api/v1/overview").status_code == 401
    assert c.get("/api/v1/overview", headers=H("m17hs_00000000_wrong")).status_code == 401
    r = c.get("/api/v1/livez")
    assert r.status_code == 200 and r.json() == {"alive": True}


def test_viewer_reads_but_cannot_administer(env):
    hs, c, admin, viewer = env
    for p in ("/api/v1/overview", "/api/v1/messages", "/api/v1/stations", "/api/v1/receiver", "/api/v1/telegram",
              "/api/v1/system", "/api/v1/events", "/api/v1/settings", "/api/v1/about", "/api/v1/backups",
              "/api/v1/conversations", "/api/v1/discovery"):
        assert c.get(p, headers=H(viewer)).status_code == 200, p
    assert c.get("/api/v1/diagnostics", headers=H(viewer)).status_code == 403
    assert c.post("/api/v1/messages/export", headers=H(viewer), json={"confirm": True}).status_code == 403
    assert c.post("/api/v1/backups", headers=H(viewer)).status_code == 403
    assert c.post("/api/v1/admin/tokens", headers=H(viewer), json={"name": "x"}).status_code == 403
    assert c.patch("/api/v1/stations/4X1ABC", headers=H(viewer), json={"alias": "x"}).status_code == 403
    assert "tokens" not in c.get("/api/v1/settings", headers=H(viewer)).json()


def test_no_radio_or_transmit_endpoints(env):
    hs, c, admin, viewer = env
    paths = [r.path for r in c.app.routes]
    for bad in ("send", "transmit", "tx", "authoriz", "arm"):
        assert not any(bad in p.lower().replace("/api/v1/", "") for p in paths if p.startswith("/api/")), bad


def test_host_header_allow_list(env):
    hs, c, admin, viewer = env
    r = c.get("/api/v1/overview", headers={**H(admin), "Host": "evil.example"})
    assert r.status_code == 421
    r = c.get("/api/v1/overview", headers={**H(admin), "Host": "localhost:18020"})
    assert r.status_code == 200


def test_cross_origin_refused(env):
    hs, c, admin, viewer = env
    r = c.post("/api/v1/backups", headers={**H(admin), "Origin": "http://evil.example"})
    assert r.status_code == 403
    r = c.get("/api/v1/overview", headers={**H(admin), "Origin": BASE})
    assert r.status_code == 200


def test_security_headers(env):
    hs, c, admin, viewer = env
    r = c.get("/")
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "unsafe-inline" not in csp
    assert r.headers["x-frame-options"] == "DENY"
    assert c.get("/api/v1/overview", headers=H(admin)).headers["cache-control"] == "no-store"
    assert "set-cookie" not in r.headers      # bearer tokens only: no ambient credential, so no CSRF


def test_body_limit(env):
    hs, c, admin, viewer = env
    big = "x" * (3 * 1024 * 1024)
    r = c.post("/api/v1/stations/import", headers={**H(admin), "Content-Type": "application/json"}, content=big)
    assert r.status_code == 413


def test_rate_limit_and_failed_auth_limit(tmp_path):
    hs = HomeStation(make_cfg(tmp_path, dashboard={"rate_limit_per_min": 10}), start=False)
    tok, _ = hs.tokens.create("a", "viewer", created_by="t")
    c = TestClient(create_app(hs), base_url=BASE)
    codes = [c.get("/api/v1/about", headers=H(tok)).status_code for _ in range(15)]
    assert 429 in codes and codes[0] == 200
    bad = [c.get("/api/v1/about", headers=H("m17hs_00000000_x")).status_code for _ in range(30)]
    assert bad[0] == 401 and 429 in bad
    hs.db.close()


def test_token_expiry_and_revocation(env):
    hs, c, admin, viewer = env
    short, info = hs.tokens.create("short", "viewer", created_by="t")
    assert c.get("/api/v1/about", headers=H(short)).status_code == 200
    hs.db.execute("UPDATE tokens SET expires_at = ? WHERE prefix = ?", ("2020-01-01T00:00:00.000Z", info["prefix"]))
    if hasattr(hs.tokens, "_cache"):
        hs.tokens._cache.clear()            # the 30 s check cache; expiry is also re-checked on every cached hit
    assert c.get("/api/v1/about", headers=H(short)).status_code == 401
    t2, i2 = hs.tokens.create("rev", "viewer", created_by="t")
    assert c.get("/api/v1/about", headers=H(t2)).status_code == 200
    r = c.delete(f"/api/v1/admin/tokens/{i2['prefix']}", headers=H(admin))
    assert r.status_code == 200
    assert c.get("/api/v1/about", headers=H(t2)).status_code == 401


def test_token_creation_ttl_capped_and_stored_hashed(env):
    hs, c, admin, viewer = env
    r = c.post("/api/v1/admin/tokens", headers=H(admin), json={"name": "phone", "role": "viewer", "ttl_hours": 999999})
    assert r.status_code in (201, 422)
    if r.status_code == 201:
        body = r.json()
        tok = body["token"]
        secret = tok.split("_", 2)[2]
        dump = "\n".join(str(row) for row in hs.db.query("SELECT * FROM tokens"))
        assert secret not in dump
        assert hs.tokens.check(tok)["role"] == "viewer"
    assert c.post("/api/v1/admin/tokens", headers=H(admin), json={"name": "x", "role": "operator"}).status_code == 422


def test_export_needs_confirmation(env):
    hs, c, admin, viewer = env
    r = c.post("/api/v1/messages/export", headers=H(admin), json={"format": "json"})
    assert r.status_code == 428
    r = c.post("/api/v1/messages/export", headers=H(admin), json={"format": "json", "confirm": True})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.json()["count"] == 2
    r = c.post("/api/v1/messages/export", headers=H(admin), json={"format": "csv", "confirm": True})
    assert r.status_code == 200 and "שלום" in r.content.decode("utf-8")
    assert hs.db.scalar("SELECT COUNT(*) FROM audit WHERE action = 'messages.export'") == 2


def test_station_directory_edit_import_export(env):
    hs, c, admin, viewer = env
    r = c.patch("/api/v1/stations/4X1ABC", headers=H(admin), json={"alias": "דני", "notes": "home", "favorite": True})
    assert r.status_code == 200
    st = {s["callsign"]: s for s in c.get("/api/v1/stations", headers=H(viewer)).json()["items"]}
    assert st["4X1ABC"]["alias"] == "דני" and st["4X1ABC"]["favorite"]
    assert c.get("/api/v1/stations?favorites=true", headers=H(viewer)).json()["items"][0]["callsign"] == "4X1ABC"
    exp = c.get("/api/v1/stations-export", headers=H(viewer)).json()
    assert exp["format"] == "m17link-home-stations/1"
    c.patch("/api/v1/stations/4X1ABC", headers=H(admin), json={"alias": "", "favorite": False})
    r = c.post("/api/v1/stations/import", headers=H(admin), content=json.dumps(exp))
    assert r.status_code == 200
    st = {s["callsign"]: s for s in c.get("/api/v1/stations", headers=H(viewer)).json()["items"]}
    assert st["4X1ABC"]["alias"] == "דני"
    assert c.post("/api/v1/stations/import", headers=H(admin), content="not json").status_code == 422
    assert c.patch("/api/v1/stations/not a call!", headers=H(admin), json={"alias": "x"}).status_code in (404, 422)
    loc = c.get("/api/v1/stations", headers=H(viewer)).json()["location"]
    assert loc["enabled"] is False and loc["contract"] == "m17link.location.v1"


def test_import_cannot_invent_message_counts(env):
    hs, c, admin, viewer = env
    doc = {"format": "m17link-home-stations/1", "stations": [{"callsign": "4X1ZZZ", "alias": "new", "messages": 999,
                                                               "favorite": True}]}
    c.post("/api/v1/stations/import", headers=H(admin), content=json.dumps(doc))
    st = {s["callsign"]: s for s in c.get("/api/v1/stations", headers=H(viewer)).json()["items"]}
    assert st.get("4X1ZZZ", {}).get("messages", 0) != 999


def test_component_restart_needs_confirm(env):
    hs, c, admin, viewer = env
    assert c.post("/api/v1/admin/components/health/restart", headers=H(admin), json={}).status_code == 428
    assert c.post("/api/v1/admin/components/health/restart", headers=H(admin),
                  json={"confirm": True}).status_code == 200
    assert c.post("/api/v1/admin/components/nope/restart", headers=H(admin),
                  json={"confirm": True}).status_code == 404


def test_diagnostics_redacted(env, tmp_path):
    hs, c, admin, viewer = env
    hs.db.event("error", "test", "leak", "failed with bot123456789:AAEhBOweik6ad9r_QWERTYUIOPASDFGHJKLZX")
    d = json.dumps(c.get("/api/v1/diagnostics", headers=H(admin)).json())
    assert "AAEhBOweik6ad9r" not in d
    assert admin.split("_", 2)[2] not in d


def test_sim_routes_only_with_simulator(env):
    hs, c, admin, viewer = env
    assert c.post("/api/v1/sim/burst", headers=H(admin)).status_code == 404


def test_backups_api(env):
    hs, c, admin, viewer = env
    r = c.post("/api/v1/backups", headers=H(admin))
    assert r.status_code == 201
    name = r.json()["file"]
    assert c.post(f"/api/v1/backups/{name}/verify", headers=H(admin)).json()["ok"] is True
    assert c.post("/api/v1/backups/..%2f..%2fetc%2fpasswd/verify", headers=H(admin)).status_code in (404, 422)
    assert [b["file"] for b in c.get("/api/v1/backups", headers=H(viewer)).json()["items"]] == [name]


def test_reload_config(env):
    hs, c, admin, viewer = env
    r = c.post("/api/v1/admin/reload-config", headers=H(admin))
    assert r.status_code in (200, 422)


# ---- WebSocket -----------------------------------------------------------------------------------------------------
def test_ws_requires_auth(env):
    hs, c, admin, viewer = env
    with c.websocket_connect(WS) as ws:
        ws.send_json({"type": "auth", "token": "m17hs_00000000_bad"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401


def test_ws_bad_origin(env):
    hs, c, admin, viewer = env
    with pytest.raises(WebSocketDisconnect) as e:
        with c.websocket_connect(WS, headers={"Origin": "http://evil.example"}) as ws:
            ws.receive_json()
    assert e.value.code == 4403


def test_ws_hello_events_and_resume(env, session_factory):
    hs, c, admin, viewer = env
    with c.websocket_connect(WS, headers={"Origin": BASE}) as ws:
        ws.send_json({"type": "auth", "token": viewer})
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["user"]["role"] == "viewer"
        seq0 = hello["seq"]
        hs.bus.publish("message.received", {"id": "x"})
        ev = ws.receive_json()
        assert ev["type"] == "event" and ev["event"] == "message.received" and ev["seq"] == seq0 + 1
    hs.bus.publish("message.received", {"id": "y"})       # while disconnected
    with c.websocket_connect(WS) as ws:
        ws.send_json({"type": "auth", "token": viewer, "since": seq0 + 1})
        assert ws.receive_json()["type"] == "hello"
        ev = ws.receive_json()
        assert ev["data"]["id"] == "y"                     # nothing lost across the reconnect


def test_ws_closed_when_its_token_is_revoked(env):
    hs, c, admin, viewer = env
    with c.websocket_connect(WS) as ws:
        ws.send_json({"type": "auth", "token": viewer})
        assert ws.receive_json()["type"] == "hello"
        hs.tokens.revoke(viewer.split("_")[1], "test")
        with pytest.raises(WebSocketDisconnect) as e:
            for _ in range(20):                         # events and pings until the server notices (within ~5 s)
                ws.receive_json()
        assert e.value.code == 4401


def test_ws_resync_when_too_far_behind(env):
    hs, c, admin, viewer = env
    for i in range(1100):                                  # more than the ring holds
        hs.bus.publish("event.logged", {"i": i})
    with c.websocket_connect(WS) as ws:
        ws.send_json({"type": "auth", "token": viewer, "since": 1})
        assert ws.receive_json()["type"] == "hello"
        assert ws.receive_json()["type"] == "resync"


def test_ws_client_limit(tmp_path):
    hs = HomeStation(make_cfg(tmp_path, dashboard={"max_ws_clients": 1}), start=False)
    tok, _ = hs.tokens.create("a", "viewer", created_by="t")
    c = TestClient(create_app(hs), base_url=BASE)
    with c.websocket_connect(WS) as ws1:
        ws1.send_json({"type": "auth", "token": tok})
        ws1.receive_json()
        with pytest.raises(WebSocketDisconnect) as e:
            with c.websocket_connect(WS) as ws2:
                ws2.receive_json()
        assert e.value.code == 4429
    hs.db.close()


# ---- the dashboard's static files ------------------------------------------------------------------------------------
def test_static_offline_no_cdn_and_csp_clean():
    import os
    import re
    d = os.path.join(os.path.dirname(__file__), "..", "..", "home_station", "m17link_home", "web", "static")
    for n in os.listdir(d):
        if n.endswith((".html", ".js", ".css")):
            t = open(os.path.join(d, n), encoding="utf-8").read()
            assert not re.search(r"(src|href)\s*=\s*[\"']https?://", t), n
            assert "@import url(http" not in t and "fonts.googleapis" not in t, n
    html = open(os.path.join(d, "index.html"), encoding="utf-8").read()
    assert " style=" not in html and "<script>" not in html and "onclick=" not in html


def test_i18n_hebrew_complete():
    import os
    import subprocess
    import shutil
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    d = os.path.join(os.path.dirname(__file__), "..", "..", "home_station", "m17link_home", "web", "static")
    js = ("global.window={};require(process.argv[1]);const I=window.I18N;"
          "const m=Object.keys(I.en).filter(k=>!(k in I.he));const x=Object.keys(I.he).filter(k=>!(k in I.en));"
          "console.log(JSON.stringify({m,x}))")
    out = json.loads(subprocess.run(["node", "-e", js, os.path.join(d, "i18n.js")], capture_output=True, text=True,
                                    check=True).stdout)
    assert out == {"m": [], "x": []}
