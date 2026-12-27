# SPDX-License-Identifier: MIT
"""RC2.2 telemetry API (SIMULATION, SYNTHETIC): card, history, link quality, export and the simulation-only demo."""
from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient

from m17link_vgw import fieldtelemetry
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import RxFrame, SignalReport
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend


def _wait(c, sid, n, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        r = c.get(f"/api/v1/stations/{sid}/telemetry").json()
        if r["reports"] >= n:
            return r
        time.sleep(0.05)
    return r


def _demo(client):
    client.gw.set_location_switch("store_history", True, "test")                # these tests look at the stored history
    r = client.post("/api/v1/telemetry/demo").json()
    assert r["simulated"] and r["station"] == "N0FIELD" and r["label"] == "SYNTHETIC / SIMULATION"
    return _wait(client, "N0FIELD", 60)


def test_demo_card_shows_values_with_provenance_and_unavailable_fields(client):
    c = _demo(client)
    assert c["simulated"] and c["reports"] >= 60
    assert c["distance_m"]["available"] and c["distance_m"]["provenance"] == "DERIVED"
    assert c["bearing_deg"]["available"] and c["bearing_deg"]["cardinal"]
    assert c["movement"]["available"] and c["speed_mps"]["provenance"] == "DECLARED"
    assert c["cumulative_distance_m"]["value"] > 20_000 and c["cumulative_distance_m"]["jitter"] >= 0
    # fix time and receive time are separate values; the fix age comes only from the fix time
    assert c["fix_time"]["available"] and c["last_rx_time"]["available"]
    assert c["fix_time"]["value"] != c["last_rx_time"]["value"]
    assert c["fix_age_s"]["available"] and c["report_age_s"]["available"]
    # never invented
    assert c["satellites"] == {"available": False, "value": None, "unit": "count", "reason": "not_carried"}
    assert c["battery_pct"]["available"] and c["battery_pct"]["provenance"] == "DECLARED"
    assert c["position_status"]["basis"] == "fix_time"


def test_a_report_without_fix_time_or_rssi_stays_unavailable(client):
    client.gw.location.ingest(RxFrame("location", "4X9OLD", location={"lat": 31.9, "lon": 35.02},
                                      rx_time=time.time() - 30, simulated=True))
    c = client.get("/api/v1/stations/4X9OLD/telemetry").json()
    assert c["fix_time"]["available"] is False and c["fix_time"]["reason"] == "fix_time_unknown"
    assert c["fix_age_s"]["available"] is False and c["report_age_s"]["available"]
    assert c["position_status"]["basis"] == "received_time"
    assert c["rssi_dbm"]["available"] is False and c["altitude_m"]["reason"] == "not_carried"
    assert c["speed_mps"]["available"] is False and c["battery_pct"]["available"] is False
    lq = client.get("/api/v1/stations/4X9OLD/telemetry/linkq").json()
    assert lq["features"] == [] and lq["coverage_inferred"] is False and lq["refused_without_measurement"] == 1
    e = client.get("/api/v1/stations/NOBODY/telemetry").json()
    assert e["reports"] == 0 and not e["distance_m"]["available"] and e["distance_m"]["reason"] == "no_data"


def test_history_linkq_and_exports(client):
    client.gw.set_location_switch("export_coordinates", True, "test")
    _demo(client)
    h = client.get("/api/v1/stations/N0FIELD/telemetry/history").json()
    pts = h["points"]
    assert len(pts) >= 58 and h["summary"]["out_of_order"] == 1
    assert all(p["time_basis"] == "fix_time" for p in pts)
    assert [p["t"] for p in pts] == sorted(p["t"] for p in pts)
    assert any(p["rssi_dbm"] is None for p in pts) and any(p["rssi_dbm"] is not None for p in pts)
    assert pts[-1]["cumulative_m"] >= pts[len(pts) // 2]["cumulative_m"]
    lq = client.get("/api/v1/stations/N0FIELD/telemetry/linkq").json()
    with_rssi = sum(1 for p in pts if p["rssi_dbm"] is not None)
    assert len(lq["features"]) == with_rssi and lq["coverage_inferred"] is False
    assert all(f["properties"]["provenance"] == "MEASURED" for f in lq["features"])
    r = client.get("/api/v1/stations/N0FIELD/telemetry/export?fmt=csv")
    assert r.status_code == 200 and r.text.startswith("# m17link.telemetry.v1") and "telemetry-N0FIELD.csv" in \
        r.headers["content-disposition"]
    g = json.loads(client.get("/api/v1/stations/N0FIELD/telemetry/export?fmt=geojson").text)
    assert g["schema"] == "m17link.telemetry.v1" and g["units"]
    x = client.get("/api/v1/stations/N0FIELD/telemetry/export?fmt=gpx").text
    assert x.count("<trkpt") >= 58
    assert client.get("/api/v1/stations/N0FIELD/telemetry/export?fmt=kml").status_code == 422


def test_demo_frames_are_deterministic_and_simulated(make_cfg):
    gw = Gateway(make_cfg("det"))
    a = fieldtelemetry.demo_frames(gw, now=1_800_000_000.0)
    b = fieldtelemetry.demo_frames(gw, now=1_800_000_000.0)
    assert [(f.rx_time, f.location, f.signal.rssi_dbm) for f in a] == [(f.rx_time, f.location, f.signal.rssi_dbm)
                                                                       for f in b]
    assert all(f.simulated for f in a) and a[-1].rx_time == 1_800_000_000.0
    assert sum(1 for f in a if f.location.get("fix_valid") is False) == 1
    assert sum(1 for f in a if f.signal == SignalReport()) > 0


def test_demo_is_refused_on_a_radio_that_is_not_the_simulator(make_cfg):
    cfg = make_cfg("dm", radio={"backend": "dm32", "tx_enabled": False}, security={"auth_required": False})
    gw = Gateway(cfg, backend=Dm32SimBackend(cfg))
    with TestClient(create_app(gw, static_dir="/nonexistent")) as c:
        assert c.post("/api/v1/telemetry/demo").status_code == 404


def test_existing_location_endpoints_are_unchanged(client):
    client.gw.set_location_switch("export_coordinates", True, "test")
    _demo(client)
    p = client.get("/api/v1/positions").json()
    assert p["gateway"]["source"] == "configured" and any(s["station_id"] == "N0FIELD" for s in p["stations"])
    assert client.get("/api/v1/tracks/N0FIELD").json()
    assert client.get("/api/v1/tracks/N0FIELD/export?fmt=gpx").status_code == 200
    assert client.get("/api/v1/stations/N0FIELD").json()["position"]["lat"]


def _loc(client, sid, age, **kw):
    now = time.time()
    loc = {"lat": 31.9, "lon": 35.02, "fix_time": now - age, "speed_mps": 10.0, "course_deg": 90.0,
           "fix_valid": True, **kw}
    client.gw.location.ingest(RxFrame("location", sid, location=loc, rx_time=now, simulated=True))


def test_predicted_position_is_a_labelled_bounded_estimate_and_never_stored(client):
    _loc(client, "4X9PRD", 10)
    before = client.get("/api/v1/stations/4X9PRD/telemetry/history").json()
    p = client.get("/api/v1/stations/4X9PRD/telemetry/predicted").json()
    assert p["available"] and p["estimated"] and p["measurement"] is False and "ESTIMATED" in p["label"]
    assert p["lon"] > 35.02 and abs(p["lat"] - 31.9) < 1e-4 and 0 < p["dt_s"] <= p["horizon_s"]
    assert p["radius_m"] > 10 and p["accuracy_assumed"] and p["from"]["lat"] == 31.9
    after = client.get("/api/v1/stations/4X9PRD/telemetry/history").json()
    assert after == before                                         # history untouched
    assert client.get("/api/v1/stations/4X9PRD/telemetry").json()["reports"] == 1


def test_no_prediction_when_stale_invalid_or_still(client):
    _loc(client, "4X9STL", 120)
    assert client.get("/api/v1/stations/4X9STL/telemetry/predicted").json()["reason"] == "stale"
    _loc(client, "4X9STP", 5, speed_mps=0.0)
    assert client.get("/api/v1/stations/4X9STP/telemetry/predicted").json()["reason"] == "not_moving"
    _loc(client, "4X9INV", 5)
    _loc(client, "4X9INV", 2, fix_valid=False)
    assert client.get("/api/v1/stations/4X9INV/telemetry/predicted").json()["available"] is False
    assert client.get("/api/v1/stations/NOBODY/telemetry/predicted").json()["reason"] == "no_data"
