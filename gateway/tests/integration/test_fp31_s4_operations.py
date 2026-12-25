# SPDX-License-Identifier: MIT
"""SIMULATION. The operator's view: radio identity, role, mode, refusals and pending deliveries."""
import pytest
from fastapi.testclient import TestClient

from vgw_fakes import wait_until

pytestmark = pytest.mark.integration


@pytest.fixture
def client(sim_app):
    gw, app = sim_app(field={"station": "4X1ABC"})
    with TestClient(app) as c:
        c.gw = gw
        yield c


def ops(c):
    r = c.get("/api/v1/operations")
    assert r.status_code == 200, r.text
    return r.json()


def test_identity_role_and_mode_never_guess(client):
    o = ops(client)
    assert [r["id"] for r in o["radios"]] == ["vehicle", "field"]
    assert o["radios"][1]["callsign"] == "4X1ABC"
    assert o["role"]["schema"] == "fp31.role" and o["role"]["effective"] == "unknown"      # a simulator reports none
    assert o["role"]["evidence"]["callsign_match"] is None
    assert o["link_mode"]["effective"] == "unknown" and o["link_mode"]["data"] == "unconfirmed"
    assert o["tx_refusal"] is None
    assert o["ptt_priority"] == {"policy": "local", "immediate_during_host_tx": False, "hardware_verified": False}


def test_every_refusal_is_a_stable_code(client):
    client.post("/api/v1/radio/inhibit?on=true")
    assert ops(client)["tx_refusal"]["code"] == "inhibited"


def test_an_acknowledgement_confirms_data_and_a_position_has_an_age(client):
    r = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "בדיקה"})
    assert r.status_code == 201, r.text
    wait_until(lambda: ops(client)["pending"]["messages"]["queued"] == 0, what="the text to leave")
    wait_until(lambda: ops(client)["link_mode"]["data"] == "confirmed", what="the receipt", timeout=20)
    assert client.post("/api/v1/sim", json={"action": "position", "station": "4X1ABC"}).status_code == 200
    wait_until(lambda: ops(client)["radios"][1]["position_status"] not in (None, "missing"), what="a position", timeout=30)
    assert ops(client)["radios"][1]["position_age_s"] is not None


def test_the_view_needs_a_login(sim_app):
    _, app = sim_app("auth", security={"auth_required": True})
    with TestClient(app) as c:
        assert c.get("/api/v1/operations").status_code == 401
