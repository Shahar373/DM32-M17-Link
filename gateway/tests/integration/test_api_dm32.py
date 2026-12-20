# SPDX-License-Identifier: MIT
"""GET /api/v1/radio/dm32: with the simulator radio selected and over a SIMULATED DM32 (no serial port, no radio)."""
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend


def cfg_dm32(make_cfg, sub, **kw):
    return make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True}, security={"auth_required": False}, **kw)


def test_the_api_for_a_gateway_whose_radio_is_not_the_dm32(client):
    r = client.get("/api/v1/radio/dm32").json()
    assert r["selected"] is False and r["simulated"] is True and "validation" in r and r["backend"] == "simulator"
    assert client.get("/api/v1/radio/dm32/validate").json()["checks"]


def test_the_api_over_a_simulated_dm32(make_cfg):
    cfg = cfg_dm32(make_cfg, "m4")
    be = Dm32SimBackend(cfg)
    gw = Gateway(cfg, backend=be)
    with TestClient(create_app(gw, static_dir="/nonexistent")) as c:
        import time
        end = time.time() + 10
        while time.time() < end and be.state != "connected":
            time.sleep(0.1)
        r = c.get("/api/v1/radio/dm32").json()
        assert r["selected"] and r["simulated"] and r["serial"]["connected"]
