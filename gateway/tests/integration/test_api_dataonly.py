# SPDX-License-Identifier: MIT
"""DATA ONLY status through the real API on the simulator (SIMULATION). There is no DATA ONLY transport: the service shows
a status model and scripted simulator transfers, and refuses to simulate on a physical backend."""
from __future__ import annotations

import pytest
from vgw_fakes import wait_until

from m17link_vgw.core.dataonly import DataOnlyService, LEVELS
from m17link_vgw.core.messages import MessageError


def test_info_says_simulation_stage_and_no_transport(client):
    d = client.get("/api/v1/dataonly").json()
    assert d["info"]["stage"] == "simulation" and d["info"]["transport"] is False and d["info"]["can_simulate"] is True
    assert "played_on_handheld" not in d["info"]["levels"]


def test_confirmed_transfer_reaches_delivered_with_ack_visible(client):
    r = client.post("/api/v1/dataonly/simulate", json={"peer": "4x1abc", "size": 1500, "confirmed": True})
    assert r.status_code == 201, r.text
    ref = r.json()["ref"]
    wait_until(lambda: client.get("/api/v1/dataonly").json()["items"][0]["state"] == "delivered", what="delivered", timeout=15)
    it = client.get("/api/v1/dataonly").json()["items"][0]
    assert it["ref"] == ref and it["ack"] == "received" and it["level"] == "app_delivered" and it["done"] == it["fragments"]
    assert it["simulated"] is True and it["peer"] == "4X1ABC"


@pytest.mark.parametrize("outcome,ack", [("failed", "missing"), ("rejected", "rejected"), ("expired", "missing"),
                                         ("sent_unconfirmed", "none")])
def test_non_delivered_outcomes_are_never_shown_as_delivered(client, outcome, ack):
    client.post("/api/v1/dataonly/simulate", json={"size": 300, "outcome": outcome})
    wait_until(lambda: client.get("/api/v1/dataonly").json()["items"][0]["state"] == outcome, what=outcome, timeout=15)
    it = client.get("/api/v1/dataonly").json()["items"][0]
    assert it["state"] != "delivered" and it["ack"] == ack and it["level"] != "app_delivered"


def test_cancel_and_bad_requests(client):
    ref = client.post("/api/v1/dataonly/simulate", json={"size": 3000}).json()["ref"]
    assert client.post(f"/api/v1/dataonly/{ref}/cancel").json()["state"] == "cancelled"
    assert client.post(f"/api/v1/dataonly/{ref}/cancel").status_code == 409
    assert client.post("/api/v1/dataonly/simulate", json={"size": 0}).status_code == 422
    assert client.post("/api/v1/dataonly/simulate", json={"size": 10, "outcome": "played"}).status_code == 422
    assert client.post("/api/v1/dataonly/nope/cancel").status_code == 404


def test_refused_on_a_physical_backend(make_cfg):
    cfg = make_cfg("pdo", radio={"backend": "pluto"})
    from m17link_vgw.events import EventBus
    with pytest.raises(MessageError) as e:
        DataOnlyService(cfg, EventBus()).simulate("4X1ABC", 100)
    assert e.value.code == "not_simulated"
    assert "played_on_handheld" not in LEVELS
