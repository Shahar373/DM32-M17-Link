# SPDX-License-Identifier: MIT
"""SIMULATION. The four location switches over the API and the event socket (S8-22, contract C13)."""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from test_rc23_receive import FIELD, GW, d1, frame

LAT, LON = 32.0853, 34.7818
HOME = (31.7767, 35.2345)
COORDS = ("32.085", "34.781", "31.776", "35.234")


def build(make_cfg, **location):
    c = make_cfg("api", gateway={"callsign": GW, "latitude": HOME[0], "longitude": HOME[1]}, field={"station": FIELD},
                 security={"auth_required": False}, telegram={"enabled": False}, location=location)
    gw = Gateway(c)
    return gw, create_app(gw)


def routes(c) -> dict[str, str]:
    """Every answer that can carry a position, as text."""
    urls = ["/api/v1/dashboard", "/api/v1/positions", "/api/v1/stations", f"/api/v1/stations/{FIELD}",
            f"/api/v1/tracks/{FIELD}", f"/api/v1/stations/{FIELD}/telemetry", "/api/v1/gateway/position",
            "/api/v1/gateway/status", "/api/v1/status", "/api/v1/settings",
            "/api/v1/diagnostics", "/api/v1/settings/backup"]
    out = {}
    for u in urls:
        r = c.get(u)
        assert r.status_code in (200, 404), (u, r.status_code, r.text[:200])
        out[u] = r.text
    return out


def test_display_off_no_route_and_no_socket_says_where(make_cfg):
    gw, app = build(make_cfg)
    with TestClient(app) as c:
        assert gw.rc23.ingest(frame(d1(1, LAT, LON)))["accepted"]
        seen = routes(c)
        assert any("32.085" in v for v in seen.values())                 # the check below can fail
        assert c.post("/api/v1/settings/location", json={"switch": "local_display", "value": False}).status_code == 200
        for url, text in routes(c).items():
            assert not [x for x in COORDS if x in text], url
        assert '"position_withheld":true' in c.get("/api/v1/positions").text
        with c.websocket_connect("/api/v1/ws?since=1") as ws:
            first = ws.receive_text()
            assert gw.rc23.ingest(frame(d1(2, LAT + .001, LON)))["accepted"]
            got = [first] + [ws.receive_text() for _ in range(3)]
        assert not [x for x in COORDS for m in got if x in m]


@pytest.mark.parametrize("on,asked", [(False, False), (False, True), (True, False), (True, True)])
def test_coordinates_leave_in_a_file_only_under_the_switch_and_when_asked(make_cfg, on, asked):
    gw, app = build(make_cfg, store_history=True, export_coordinates=on)
    with TestClient(app) as c:
        assert gw.rc23.ingest(frame(d1(1, LAT, LON)))["accepted"]
        q = "&include_positions=true" if asked else ""
        for base in (f"/api/v1/tracks/{FIELD}/export", f"/api/v1/stations/{FIELD}/telemetry/export"):
            for fmt in ("gpx", "geojson"):
                r = c.get(f"{base}?fmt={fmt}{q}")
                if on:                                  # choosing the format is the asking
                    assert r.status_code == 200 and "32.085" in r.text
                else:
                    assert (r.status_code, r.json()["error"]) == (409, "location_export_off")
            r = c.get(f"{base}?fmt=csv{q}")
            assert r.status_code == 200 and "m17-vd-location-d1" in r.text
            assert ("32.085" in r.text) is (on and asked)
            assert r.headers.get("x-location-withheld") == (None if on and asked else "1")
        z = zipfile.ZipFile(io.BytesIO(c.get("/api/v1/diagnostics/export" + ("?location=keep" if asked else "")).content))
        everything = "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
        assert ("31.776" in everything) is (on and asked)
        b = c.get("/api/v1/settings/backup" + ("?include_positions=true" if asked else "")).json()
        assert b["contains_coordinates"] is (on and asked) and (b["config"]["gateway"]["latitude"] is None) is not (on and asked)


def test_the_switch_wins_over_a_station_that_says_no(make_cfg):
    gw, app = build(make_cfg, store_history=True, export_coordinates=True)
    with TestClient(app) as c:
        assert gw.rc23.ingest(frame(d1(1, LAT, LON)))["accepted"]
        gw.stations.update(FIELD, {"allow_location": False})
        assert c.get(f"/api/v1/tracks/{FIELD}/export?fmt=gpx&include_positions=true").status_code == 409


def test_one_switch_per_request_with_confirmation_and_an_audit_line(make_cfg):
    gw, app = build(make_cfg)
    with TestClient(app) as c:
        for switch in ("store_history", "external_sharing", "export_coordinates"):
            r = c.post("/api/v1/settings/location", json={"switch": switch, "value": True})
            assert (r.status_code, r.json()["error"]) == (409, "confirmation_required")
            r = c.post("/api/v1/settings/location", json={"switch": switch, "value": True, "confirm": True})
            assert r.status_code == 200 and r.json()[switch] is True
            assert c.post("/api/v1/settings/location", json={"switch": switch, "value": False}).json()[switch] is False
        for bad in ({"switch": "all", "value": True}, {"switch": "store_history", "value": "true", "confirm": True}):
            assert c.post("/api/v1/settings/location", json=bad).status_code == 422
        log = [e["message"] for e in gw.db.all("SELECT message FROM events")]
        assert sum(m.startswith("location switch store_history ON by ") for m in log) == 1
        assert c.post("/api/v1/settings", json={"location_sharing": True, "confirm": True}).status_code == 200
        assert gw.location_policy.external_sharing is True and gw.location_policy.store_history is False


def test_a_restore_switches_nothing_on_and_says_what_was(make_cfg):
    gw, app = build(make_cfg, store_history=True, export_coordinates=True)
    with TestClient(app) as c:
        backup = c.get("/api/v1/settings/backup").json()
    gw2, app2 = build(make_cfg)
    gw2.set_location_switch("store_history", False, "test")
    with TestClient(app2) as c:
        r = c.post("/api/v1/settings/restore", json=backup).json()
        assert r["location_was_on"] == ["store_history", "export_coordinates"] and r["contains_coordinates"] is False
        assert gw2.location_policy.store_history is False
