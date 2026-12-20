# SPDX-License-Identifier: MIT
"""A configured radio that is not there: backend "pluto" with pyadi-iio (``adi``) not importable.

The application starts, /status shows the radio 'unavailable' with an alert, reading messages works, and a message
sent through the API is queued with a "waiting: ..." reason (tx_disabled, or not_armed with tx_enabled) and never
transmitted. The Internet probe is the test's fake (no network).
"""
from __future__ import annotations

import sys

from fastapi.testclient import TestClient
from vgw_fakes import wait_until

from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway


def test_pluto_missing_gateway_keeps_running(make_cfg, monkeypatch):
    monkeypatch.setitem(sys.modules, "adi", None)
    cfg = make_cfg("hw", radio={"backend": "pluto"}, security={"auth_required": False})
    gw = Gateway(cfg)
    assert gw.backend.kind == "pluto" and gw.backend.physical
    with TestClient(create_app(gw, static_dir="/nonexistent")) as c:
        assert c.get("/api/v1/health").json()["ok"] is True
        wait_until(lambda: c.get("/api/v1/status").json()["radio"]["state"] == "unavailable", what="unavailable")
        s = c.get("/api/v1/status").json()
        assert s["radio"]["simulated"] is False
        al = [a for a in s["alerts"] if a["code"] == "radio"]
        assert al and al[0]["level"] == "error" and "pyadi-iio" in al[0]["text"]
        assert c.get("/api/v1/messages").status_code == 200
        r = c.get("/api/v1/radio").json()
        assert r["health"]["state"] == "unavailable" and r["tx_check"]["reason"] == "tx_disabled"
        m = c.post("/api/v1/messages", json={"station": "4X1ABC", "text": "anyone?"})
        assert m.status_code == 201
        mid = m.json()["id"]
        wait_until(lambda: c.get(f"/api/v1/messages/{mid}").json()["error"].startswith("waiting:"),
                   what="waiting reason")
        d = c.get(f"/api/v1/messages/{mid}").json()
        assert d["state"] == "QUEUED" and d["attempts"] == 0 and d["error"] == "waiting: tx_disabled"
        assert c.post("/api/v1/radio/arm").status_code == 409             # tx_enabled is false
        assert c.get("/api/v1/sim").status_code == 404


def test_pluto_missing_with_tx_enabled_waits_for_arming(make_cfg, monkeypatch):
    monkeypatch.setitem(sys.modules, "adi", None)
    cfg = make_cfg("hw2", radio={"backend": "pluto", "tx_enabled": True}, security={"auth_required": False})
    gw = Gateway(cfg)
    with TestClient(create_app(gw, static_dir="/nonexistent")) as c:
        mid = c.post("/api/v1/messages", json={"station": "4X1ABC", "text": "x"}).json()["id"]
        wait_until(lambda: c.get(f"/api/v1/messages/{mid}").json()["error"] == "waiting: not_armed",
                   what="waiting: not_armed")
