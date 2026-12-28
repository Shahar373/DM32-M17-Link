# SPDX-License-Identifier: MIT
"""SIMULATION. Phase 10, S8-65: the answer to a changed contact obeys the display switch, as the list does."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from m17link_gateway import auth
from m17link_gateway.app import Gateway
from m17link_gateway.web.server import create_app

from .conftest import make_cfg

P = (32.4321, 35.1234)


@pytest.mark.parametrize("display", [False, True])
def test_the_answer_to_a_put_is_the_contact_as_the_list_gives_it(tmp_path, display):
    gw = Gateway(make_cfg(tmp_path, location={"store_history": True, "local_display": display}))
    try:
        gw.core._on_station(SimpleNamespace(callsign="4X1QQQ", battery_mv=7400, battery_pct=80, lat=P[0], lon=P[1], loc_heard=1_800_000_000.0))
        token = auth.create_token(gw.db, "t", "operator")
        c = TestClient(create_app(gw), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + token})
        put = c.put("/api/v1/contacts/4X1QQQ", json={"name": "x", "note": "", "saved": True})
        assert put.status_code == 200 and put.json()["name"] == "x"
        assert put.json() == next(r for r in c.get("/api/v1/contacts").json()["items"] if r["callsign"] == "4X1QQQ")
        assert ("32.4321" in put.text) == display
    finally:
        gw.stop()
