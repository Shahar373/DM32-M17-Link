# SPDX-License-Identifier: MIT
"""The CPS router inside the real gateway app: cookie login, roles, CSRF. SIMULATION only.

Session 4's gateway finds and mounts the router by itself. A tree without that code mounts it here the way it would,
so that the binding is still exercised against the gateway's own authentication."""
from fastapi.testclient import TestClient

from conftest import tokens_for
from m17link_vgw.api import create_app
from m17link_vgw.api.routers import cps
from m17link_vgw.core.gateway import Gateway


def mounted(cfg):
    gw = Gateway(cfg)
    app = create_app(gw)
    if hasattr(app.state, "features") or any(getattr(r, "path", "").startswith("/api/v1/cps") for r in app.routes):
        return gw, app
    find = {r.path: r for r in app.routes if hasattr(r, "path")}
    # the gateway's own dependencies, taken from routes that use them
    viewer = find["/api/v1/status"].dependant.dependencies[0].call
    admin = find["/api/v1/radio/arm"].dependant.dependencies[0].call
    app.include_router(cps.create(cfg.gateway.data_dir, viewer=viewer, admin=admin))
    return gw, app


def test_cps_routes_use_the_gateway_roles_and_csrf(make_cfg):
    cfg = make_cfg(security={"auth_required": True, "api_rate_per_min": 100000})
    gw, app = mounted(cfg)
    ts = tokens_for(gw)
    admin_token, viewer_token = ts.create("alice", "admin"), ts.create("victor", "viewer")
    with TestClient(app) as c:
        assert c.get("/api/v1/cps/targets").status_code == 401
        csrf = c.post("/api/v1/auth/login", json={"token": admin_token}).json()["csrf"]
        features = c.get("/api/v1/features")
        if features.status_code == 200:                    # Session 4's discovery: mounted, with no problem reported
            assert [m for m in features.json()["modules"] if m["name"] == "cps"] == \
                [{"name": "cps", "available": True, "problem": ""}]
        d = c.get("/api/v1/cps/targets/a/draft").json()
        body = {"version": d["version"], "op": "add_channel",
                "args": {"channel": {"name": "בית", "rx_hz": 433_500_000}}}
        assert c.post("/api/v1/cps/targets/a/ops", json=body).json()["error"] == "csrf"
        r = c.post("/api/v1/cps/targets/a/ops", json=body, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 200 and r.json()["codeplug"]["channels"][0]["name"] == "בית"
        dev = c.get("/api/v1/cps/targets").json()[0]["device"]
        assert not dev["can_read"] and not dev["can_write"] and not dev["simulated"]
    with TestClient(app) as v:
        csrf = v.post("/api/v1/auth/login", json={"token": viewer_token}).json()["csrf"]
        assert v.get("/api/v1/cps/targets/a/draft").status_code == 200
        assert v.post("/api/v1/cps/targets/a/undo", json={"version": 2},
                      headers={"X-CSRF-Token": csrf}).status_code == 403


def test_stored_configuration_routes_are_read_only_and_guarded(make_cfg):
    cfg = make_cfg(security={"auth_required": True, "api_rate_per_min": 100000})
    gw, app = mounted(cfg)
    ts = tokens_for(gw)
    admin_token, viewer_token = ts.create("alice", "admin"), ts.create("victor", "viewer")
    base = "/api/v1/cps/targets/a/codeplug"
    with TestClient(app) as c:
        assert c.get(base).status_code == 401
        assert c.post(f"{base}/read").status_code in (401, 403)
        csrf = c.post("/api/v1/auth/login", json={"token": admin_token}).json()["csrf"]
        status = c.get(base).json()
        # this gateway has a real-radio configuration: nothing can be read, and no port is touched
        assert (status["available"], status["reason"]) == (False, "read_not_validated")
        assert c.post(f"{base}/read").json()["error"] == "csrf"
        assert c.post(f"{base}/read", headers={"X-CSRF-Token": csrf}).json()["error"] == "read_not_validated"
    with TestClient(app) as v:
        csrf = v.post("/api/v1/auth/login", json={"token": viewer_token}).json()["csrf"]
        assert v.get(base).status_code == 200
        assert v.post(f"{base}/read", headers={"X-CSRF-Token": csrf}).status_code == 403
        assert v.get(f"{base}/snapshots/20260101T000000Z-000000.m17cp.json/export").status_code == 403
