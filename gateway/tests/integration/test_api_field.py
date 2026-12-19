# SPDX-License-Identifier: MIT
"""Web API default destination: the configured field handheld (SIMULATION)."""
from __future__ import annotations

from fastapi.testclient import TestClient


def test_message_without_station_goes_to_the_field_handheld(sim_app):
    gw, app = sim_app("fld", field={"station": "4X1ABC"})
    with TestClient(app) as c:
        r = c.post("/api/v1/messages", json={"text": "שלום"})
        assert r.status_code == 201 and r.json()["station_id"] == "4X1ABC"
        f = c.get("/api/v1/field").json()
        assert f["configured"] and f["station"] == "4X1ABC"
        assert c.post("/api/v1/messages", json={"station": "4X5DEF", "text": "x"}).json()["station_id"] == "4X5DEF"


def test_message_without_station_and_no_field_is_refused(client):
    r = client.post("/api/v1/messages", json={"text": "x"})
    assert r.status_code == 422 and r.json()["detail"]["error"] == "no_station"
    f = client.get("/api/v1/field").json()
    assert f["configured"] is False and f["station"] is None
