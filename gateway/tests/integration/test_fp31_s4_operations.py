# SPDX-License-Identifier: MIT
"""SIMULATION. The operator's view: radio identity, role, mode, refusals and pending deliveries."""
import pytest
from fastapi.testclient import TestClient

from test_dm32_reliable import build
from vgw_fakes import wait_for, wait_until

from m17link_vgw.core import operations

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


@pytest.mark.asyncio
@pytest.mark.parametrize("policy,expected", [(1, ("handheld", "radio_key")), (None, ("unknown", "unknown"))])
async def test_the_requested_role_comes_from_the_radios_record_or_is_unknown(make_cfg, policy, expected):
    fw = {"device_status": True} if policy is None else {"device_status": True, "role_policy": policy}
    gw, be, _ = await build(make_cfg, f"rolerec{policy}", fw=fw)
    try:
        be.DEVICE_POLL_S = 0.2
        await wait_for(lambda: be.device_fresh() and (policy is None or be.device.get("role") is not None), timeout=15, what="the record")
        r = operations.role(gw)
        assert (r["requested"], r["source"]) == expected
    finally:
        await gw.stop()
