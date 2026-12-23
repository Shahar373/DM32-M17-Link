# SPDX-License-Identifier: MIT
"""The protocol table must agree with what the gateway does when asked. SIMULATION."""
from __future__ import annotations

import pytest
from conftest import TG
from fastapi.testclient import TestClient
from hd_stub import build
from vgw_fakes import wait_until

from m17link_vgw import _paths
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway

pytestmark = [pytest.mark.integration, pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")]
OPEN = {"auth_required": False, "api_rate_per_min": 100000}


def app_of(make_cfg, sub, **k):
    cfg = make_cfg(sub, telegram=TG, security=OPEN, **k)
    gw = Gateway(cfg)
    if hasattr(gw.backend, "auto_traffic"):
        gw.backend.auto_traffic = False
    return gw, create_app(gw, static_dir="/nonexistent")


def table(c):
    return {x["id"]: x for x in c.get("/api/v1/protocols").json()["items"]}


def test_simulator(make_cfg):
    gw, app = app_of(make_cfg, "sim", hddata={"enabled": True, "partner": "N0HD", "speed": 0})
    with TestClient(app) as c:
        t = table(c)
        assert list(t) == ["m17_packet", "m17_voice", "data_only", "hd_data", "hd_live"]
        assert all(t[p][d]["state"] == "simulated" for p in ("m17_packet", "m17_voice", "data_only", "hd_data") for d in ("rx", "tx"))
        assert t["hd_live"]["rx"]["state"] == "simulated" and t["hd_live"]["tx"] == {"state": "no", "why": "firmware_interface"}


def test_hd_live_in_the_simulator(make_cfg, tmp_path, monkeypatch):
    from m17link_hd import voice
    lib = build(tmp_path)
    if not lib:
        pytest.skip("no C compiler for the codec stub")
    gw, app = app_of(make_cfg, "live")
    with TestClient(app) as c:
        monkeypatch.setenv("M17LINK_HD_MBE", "/nonexistent.so")
        r = c.post("/api/v1/sim", json={"action": "hd_live", "value": 1})
        missing = not voice.available("imbe_4400")
        assert not missing or r.status_code == 503 and r.json()["error"] == "codec_unavailable"
        n0 = len(c.get("/api/v1/voice").json()["items"])
        monkeypatch.setenv("M17LINK_HD_MBE", lib)
        assert c.post("/api/v1/sim", json={"action": "hd_live", "value": 1}).status_code == 200
        wait_until(lambda: len(c.get("/api/v1/voice").json()["items"]) == n0 + 1, what="the call", timeout=10)
        v = c.get("/api/v1/voice").json()["items"][0]
        assert v["protocol"] == "hd_live" and v["codec"] == "imbe_4400" and v["simulated"] and v["duration_s"] == 1.0


def test_off_and_the_answer_when_asked(make_cfg):
    gw, app = app_of(make_cfg, "off")
    with TestClient(app) as c:
        assert table(c)["hd_data"]["rx"] == {"state": "off", "why": "hddata_off"}
        assert c.post("/api/v1/hddata/text", json={"text": "x"}).status_code >= 400
