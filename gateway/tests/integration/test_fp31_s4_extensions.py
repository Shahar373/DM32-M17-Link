# SPDX-License-Identifier: MIT
"""The FP3.1 extension points: feature routers, capability discovery with FP3 fallback, and the WebSocket Origin check.
Feature modules here are written into a temporary package; nothing of another session is needed or imitated."""
from __future__ import annotations

import itertools
import sys
import textwrap

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from m17link_vgw.api import create_app
from m17link_vgw.capabilities import radio_capabilities
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.events import TYPES
from m17link_vgw.security import TokenStore

pytestmark = pytest.mark.integration
_n = itertools.count()

GOOD = """
    from fastapi import APIRouter, Depends
    EVENT_TYPES = {"good.done": "something was done"}
    seen = []
    async def startup(ctx): seen.append("up")
    async def shutdown(ctx): seen.append("down")
    def build(ctx):
        r = APIRouter(prefix="/api/v1/good")
        @r.get("")
        async def read(_=Depends(ctx.viewer)):
            return {"ok": True}
        @r.post("")
        async def write(u=Depends(ctx.admin)):
            ctx.audit(u, "good write")
            return {"by": u["name"]}
        @ctx.websocket(r, "/ws", role="viewer")
        async def ws(sock, user):
            await sock.send_json({"role": user["role"]})
        return r
"""
BAD = {
    "open_route": "@r.get('')\n        async def f(): return 1",
    "viewer_writes": "@r.post('')\n        async def f(_=Depends(ctx.viewer)): return 1",
    "outside": "@r.get('/../../x')\n        async def f(_=Depends(ctx.viewer)): return 1",
    "raw_socket": "@r.websocket('/ws')\n        async def f(sock): pass",
}


def bad(name, body):
    prefix = "/other" if name == "outside" else f"/api/v1/{name}"
    return f"""
    from fastapi import APIRouter, Depends
    def build(ctx):
        r = APIRouter(prefix="{prefix}")
        {body}
        return r
"""


@pytest.fixture
def package(tmp_path, monkeypatch):
    name = f"fp31_features_{next(_n)}"
    d = tmp_path / name
    d.mkdir()
    (d / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))

    def add(module, source):
        (d / f"{module}.py").write_text(textwrap.dedent(source))
    yield name, add
    for m in [m for m in sys.modules if m.startswith(name)]:
        del sys.modules[m]


def make(make_cfg, package, **security):
    gw = Gateway(make_cfg("ext", security=security or {"auth_required": False}))
    gw.backend.auto_traffic = False
    return gw, create_app(gw, static_dir="/nonexistent", routers_package=package)


def test_modules_are_mounted_and_a_broken_one_is_only_reported(make_cfg, package):
    name, add = package
    add("good", GOOD)
    for k, v in BAD.items():
        add(k, bad(k, v))
    add("crashes", "raise RuntimeError('import fails')\n")
    add("takes_core", "from fastapi import APIRouter, Depends\ndef build(ctx):\n    r = APIRouter()\n"
        "    @r.get('/api/v1/status')\n    async def f(_=Depends(ctx.viewer)): return 1\n    return r\n")
    gw, app = make(make_cfg, name)
    with TestClient(app) as c:
        mods = {m["name"]: m for m in c.get("/api/v1/features").json()["modules"]}
        assert mods["good"]["available"] is True
        for k in [*BAD, "crashes", "takes_core"]:
            assert mods[k]["available"] is False and mods[k]["problem"], k
        assert c.get("/api/v1/good").json() == {"ok": True}
        assert c.post("/api/v1/good").json() == {"by": "local"}
        assert "gateway" in c.get("/api/v1/status").json()                   # the core is untouched
        assert c.get("/api/v1/open_route").status_code == 404
        with c.websocket_connect("/api/v1/good/ws") as s:
            assert s.receive_json() == {"role": "admin"}
        assert TYPES["good.done"]
        assert sys.modules[f"{name}.good"].seen == ["up"]
    assert sys.modules[f"{name}.good"].seen == ["up", "down"]


def test_feature_routes_keep_authentication(make_cfg, package):
    name, add = package
    add("good", GOOD)
    gw, app = make(make_cfg, name, auth_required=True)
    ts = TokenStore(gw.cfg.gateway.data_dir + "/tokens.json")
    viewer = ts.create("v", "viewer")
    with TestClient(app) as c:
        assert c.get("/api/v1/good").status_code == 401
        assert c.get("/api/v1/features").status_code == 401
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/api/v1/good/ws") as s:
                s.receive_json()
        h = {"Authorization": f"Bearer {viewer}"}
        assert c.get("/api/v1/good", headers=h).status_code == 200
        assert c.post("/api/v1/good", headers=h).status_code == 403
        with c.websocket_connect("/api/v1/good/ws", headers=h) as s:
            assert s.receive_json() == {"role": "viewer"}
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/api/v1/good/ws", headers=h | {"origin": "http://evil.example"}) as s:
                s.receive_json()


def test_without_any_module_the_gateway_runs(make_cfg, package):
    name, _ = package
    gw, app = make(make_cfg, name)
    with TestClient(app) as c:
        assert c.get("/api/v1/features").json()["modules"] == []
        assert c.get("/api/v1/health").json()["ok"] is True


def test_missing_package_is_not_fatal(make_cfg):
    gw, app = make(make_cfg, "no_such_package_here")
    with TestClient(app) as c:
        assert c.get("/api/v1/features").json()["modules"] == []


def test_contracts_and_the_shipped_lease_module(client):
    f = client.get("/api/v1/features").json()
    assert f["contracts"] == {"fp31": 2} and {"name": "lease", "available": True, "problem": ""} in f["modules"]
    assert client.get("/api/v1/system").json()["contracts"] == {"fp31": 2}


def test_event_socket_checks_the_origin(client):
    with client.websocket_connect("/api/v1/ws", headers={"origin": "http://testserver"}) as s:
        assert s.receive_json()["type"] == "hello"
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/api/v1/ws", headers={"origin": "http://evil.example"}) as s:
            s.receive_json()
    assert e.value.code == 4401


class _Adapter:
    connected = True

    class info:
        capabilities = (1 << 16) | (1 << 17) | (1 << 30)          # HDRAW, HDRAW_TX and a bit nobody knows
        firmware, protocol_version = "FP3 (test)", 1


def test_fp3_radio_reports_no_fp31_capability():
    class Backend:
        adapter = _Adapter()
    c = radio_capabilities(Backend())
    assert c["features"]["hd_data_rx"] is True
    assert c["features"]["unit_id"] is False and c["features"]["role_auto"] is False and c["features"]["link_report"] is False
    none = radio_capabilities(object())
    assert none["connected"] is False and set(none["features"].values()) == {None}          # unknown, not "no"
