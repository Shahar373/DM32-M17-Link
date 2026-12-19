# SPDX-License-Identifier: MIT
"""Stabilization checks (HOST/SIMULATION): budgets across a restart, a Gateway started twice, one error shape for
every API error, urgent messages through the API, and Telegram position answers that never arrive stale.
"""
from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient
from vgw_fakes import location_rx_frame, wait_for

from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.telegram import service as TS


async def test_tx_budget_survives_a_restart(make_cfg):
    cfg = make_cfg("budget", radio={"max_tx_per_hour": 2})
    gw1 = Gateway(cfg)
    gw1.backend.auto_traffic = False
    await gw1.start()
    a = gw1.messages.create("4X1ABC", "one", origin="web")["id"]
    b = gw1.messages.create("4X1ABC", "two", origin="web")["id"]
    await wait_for(lambda: all(gw1.messages.get(m)["state"] in ("TRANSMITTED", "ACKNOWLEDGED") for m in (a, b)),
                   timeout=10, what="two transmissions")
    await gw1.stop()
    gw2 = Gateway(cfg)                               # same data directory: as after a reboot
    gw2.backend.auto_traffic = False
    await gw2.start()
    try:
        assert gw2.gate.tx_last_hour() == 2
        assert gw2.gate.airtime_last_hour() > 0
        c = gw2.messages.create("4X1ABC", "three", origin="web")["id"]
        await gw2.messages.process()
        m = gw2.messages.get(c)
        assert m["state"] == "QUEUED" and m["error"] == "waiting: budget" and m["attempts"] == 0
        assert any(x["code"] == "tx_budget" for x in gw2.alerts())
    finally:
        await gw2.stop()


async def test_the_same_gateway_starts_and_stops_twice(make_cfg):
    gw = Gateway(make_cfg("twice"))
    gw.backend.auto_traffic = False
    for i in range(2):
        await gw.start()
        assert gw.running
        m = gw.messages.create("4X1ABC", f"run {i}", origin="web")["id"]
        await wait_for(lambda: gw.messages.get(m)["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=10,
                       what=f"transmission in run {i}")
        await gw.stop()
        assert gw.db.closed
    await gw.stop()                                  # a second stop is harmless


def test_every_error_has_the_same_shape(client):
    r = client.post("/api/v1/messages", json={"station": "4X1ABC"})           # text missing: request validation
    assert r.status_code == 422
    d = r.json()
    assert d["error"] == "invalid" and "text" in d["detail"] and d["fields"][0]["field"] == "text"
    r = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "x", "priority": "flash"})
    assert r.status_code == 422 and r.json()["error"] == "invalid"
    r = client.delete("/api/v1/health")                                        # method not allowed (Starlette)
    assert r.status_code == 405 and r.json()["error"] == "method_not_allowed"
    r = client.get("/api/v1/messages/nope")
    assert r.status_code == 404 and set(r.json()) >= {"error", "detail"}


def test_unhandled_errors_do_not_leak(sim_app, monkeypatch):
    gw, app = sim_app("leak")

    def boom(*a, **k):
        raise RuntimeError("/secret/path token=123456:ABCdef")

    monkeypatch.setattr(gw.stations, "list", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/stations")
        assert r.status_code == 500
        assert r.json() == {"error": "internal", "detail": "internal error (see Diagnostics)"}


def test_urgent_through_the_api(client):
    r = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "צריך עזרה", "priority": "urgent"})
    assert r.status_code == 201 and r.json()["priority"] == 0
    st = client.get("/api/v1/status").json()
    assert st["queue"]["detail"]["limit"] == 200


async def test_location_answers_expire_and_supersede(make_cfg):
    cfg = make_cfg("tgloc", location={"sharing_enabled": True},
                   telegram={"enabled": True, "mode": "mock", "allowed_users": [1001],
                             "routes": [{"chat_id": 5001, "station": "4X1ABC"}]})
    gw = Gateway(cfg)                                # not started: nothing flushes the outbox (as when offline)
    gw.location.ingest(location_rx_frame("4X1ABC", 31.90, 35.01))
    await gw.telegram._cmd_location(5001, "4X1ABC")
    gw.location.ingest(location_rx_frame("4X1ABC", 31.91, 35.02))
    await gw.telegram._cmd_location(5001, "4X1ABC")
    rows = gw.db.all("SELECT state, body, expires_at, error FROM tg_outbox WHERE kind='location' ORDER BY created_at")
    assert [r["state"] for r in rows] == [TS.EXPIRED, TS.QUEUED]
    assert rows[0]["error"] == "superseded by a newer position"
    assert json.loads(rows[1]["body"])["lat"] == 31.91
    assert rows[1]["expires_at"] - time.time() <= cfg.location.lost_after_s + 1
    gw.db.close()
