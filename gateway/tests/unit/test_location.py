# SPDX-License-Identifier: MIT
"""Station positions (m17link_vgw.location): validation, no-fix handling, de-duplication, ordering, freshness,
distance/bearing from the gateway and track export.

Rules under test (module docstring): never a substitute coordinate (0,0 and out-of-range refused, an invalid fix
stores nothing and records "no fix"); duplicates counted not stored; an out-of-order fix goes into the track but is
never current and never triggers the live-location hooks; statuses valid / stale / lost / missing by age.
"""
from __future__ import annotations

import csv
import io
import json
import time
import xml.etree.ElementTree as ET

import pytest
from vgw_fakes import location_rx_frame as pos

from m17link_vgw.core.stations import StationService
from m17link_vgw.events import EventBus
from m17link_vgw.location import LocationError, LocationService, validate
from m17link_vgw.storage import Database


@pytest.fixture
def loc(make_cfg):
    cfg = make_cfg(gateway={"latitude": 31.9, "longitude": 35.0}, location={"stale_after_s": 90, "lost_after_s": 180, "store_history": True})   # off by default: test_fp31_s7_live_only
    db = Database(cfg.gateway.data_dir + "/gateway.sqlite3")
    bus = EventBus()
    svc = LocationService(cfg, db, bus, StationService(db, bus))
    hooks = []
    svc.hooks.append(lambda sid, p: hooks.append((sid, p)))
    svc._test_hooks = hooks
    yield svc
    db.close()


def test_validate():
    assert validate("31.5", 35) == (31.5, 35.0)
    for bad in [(0, 0), (0.0, 0.0), (91, 0), (-91, 1), (10, 181), (10, -180.5), ("x", 1), (None, 1),
                (float("nan"), 1), (float("inf"), 1)]:
        with pytest.raises(LocationError):
            validate(*bad)
    assert validate(0.0, 35.0) == (0.0, 35.0)               # the equator is not null island


def test_invalid_coordinates_refused_and_counted(loc):
    assert loc.ingest(pos("4X1ABC", 0.0, 0.0)) is None
    assert loc.ingest(pos("4X1ABC", 123.4, 0.0)) is None
    assert loc.ingest(pos("4X1ABC", 31.9, 200.0)) is None
    assert loc.counters["invalid"] == 3
    assert loc.counters["stored"] == 0
    assert loc.current("4X1ABC") is None
    assert loc.db.scalar("SELECT COUNT(*) FROM positions") == 0


def test_no_fix_stores_nothing_and_is_recorded(loc):
    assert loc.ingest(pos("4X1ABC", 31.91, 35.01, fix_valid=False)) is None
    assert loc.counters["no_fix"] == 1
    assert "4X1ABC" in loc.no_fix
    assert loc.db.scalar("SELECT COUNT(*) FROM positions") == 0
    rows = {r["station_id"]: r for r in loc.all_current()}
    assert rows["4X1ABC"]["status"] == "missing"
    assert rows["4X1ABC"]["no_fix_since"] is not None
    assert loc._test_hooks == []
    # a later valid fix clears the no-fix mark
    assert loc.ingest(pos("4X1ABC", 31.91, 35.01))["status"] == "valid"
    assert "4X1ABC" not in loc.no_fix


def test_duplicates_counted_not_stored(loc):
    t = time.time()
    assert loc.ingest(pos("4X1ABC", 31.91, 35.01, fix_time=t)) is not None
    assert loc.ingest(pos("4X1ABC", 31.91, 35.01, fix_time=t)) is None
    assert loc.counters["duplicates"] == 1
    assert loc.counters["stored"] == 1
    assert len(loc.track("4X1ABC")) == 1
    assert len(loc._test_hooks) == 1


def test_out_of_order_goes_to_track_never_current(loc):
    now = time.time()
    new = loc.ingest(pos("4X1ABC", 31.920, 35.020, fix_time=now - 5))
    assert new["lat"] == 31.92 and len(loc._test_hooks) == 1
    old = loc.ingest(pos("4X1ABC", 31.910, 35.010, fix_time=now - 45))
    assert old["out_of_order"] is True
    assert loc.counters["out_of_order"] == 1
    cur = loc.current("4X1ABC")
    assert (cur["lat"], cur["lon"]) == (31.92, 35.02)        # unchanged
    assert len(loc._test_hooks) == 1                          # no hook for the late fix
    tr = loc.track("4X1ABC")
    assert [(p["lat"], p["out_of_order"]) for p in tr] == [(31.91, True), (31.92, False)]   # ordered by fix time


def test_fix_without_time_uses_reception_time(loc):
    p = loc.ingest(pos("4X1ABC", 31.91, 35.01, fix_time=0))
    assert p["fix_known"] is False and p["fix_time"] is None
    assert abs(p["time"] - p["rx_time"]) < 1e-6


def test_future_fix_refused(loc):
    assert loc.ingest(pos("4X1ABC", 31.91, 35.01, fix_time=time.time() + 3600)) is None
    assert loc.counters["future"] == 1


@pytest.mark.parametrize("age,status", [(0, "valid"), (60, "valid"), (120, "stale"), (179, "stale"), (200, "lost"),
                                        (2000, "lost")])
def test_status_by_age(loc, age, status):
    loc.ingest(pos("4X1ABC", 31.91, 35.01, age=age))
    cur = loc.current("4X1ABC")
    assert cur["status"] == status
    assert cur["age_s"] == pytest.approx(age, abs=2)
    assert {r["station_id"]: r["status"] for r in loc.all_current()}["4X1ABC"] == status


def test_missing_status(loc):
    loc.stations.ensure("4X5DEF")
    assert loc.status(None) == "missing"
    assert {r["station_id"]: r["status"] for r in loc.all_current()}["4X5DEF"] == "missing"


def test_too_old_fix_does_not_trigger_hooks(loc):
    loc.ingest(pos("4X1ABC", 31.91, 35.01, age=loc.cfg.location.max_fix_age_s + 100))
    assert loc.counters["too_old"] == 1
    assert loc._test_hooks == []
    assert loc.current("4X1ABC")["status"] == "lost"


def test_distance_and_bearing_from_gateway(loc):
    north = loc.ingest(pos("4X1ABC", 32.0, 35.0))            # gateway at 31.9, 35.0
    assert north["distance_m"] == pytest.approx(11119.5, rel=2e-3)
    assert north["bearing_deg"] == pytest.approx(0.0, abs=0.1)
    east = loc.ingest(pos("4X5DEF", 31.9, 35.1))
    assert east["distance_m"] == pytest.approx(9439, rel=5e-3)
    assert east["bearing_deg"] == pytest.approx(90.0, abs=0.1)
    sw = loc.ingest(pos("4Z4XYZ", 31.85, 34.95))
    assert 220 < sw["bearing_deg"] < 230


def test_no_gateway_position_no_distance(make_cfg):
    cfg = make_cfg("nogps", gateway={"latitude": None, "longitude": None})
    db = Database(cfg.gateway.data_dir + "/g.sqlite3")
    bus = EventBus()
    svc = LocationService(cfg, db, bus, StationService(db, bus))
    p = svc.ingest(pos("4X1ABC", 32.0, 35.0))
    assert "distance_m" not in p and "bearing_deg" not in p
    db.close()


def _track(loc):
    now = time.time()
    for i in range(5):
        loc.ingest(pos("4X1ABC", 31.90 + i * 0.001, 35.00 + i * 0.001, fix_time=now - 100 + i * 10, alt_m=100 + i,
                       speed_mps=1.5))
    return now


def test_export_gpx(loc):
    _track(loc)
    body, ctype = loc.export("4X1ABC", "gpx")
    assert ctype == "application/gpx+xml"
    root = ET.fromstring(body.encode("utf-8"))
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    pts = root.findall(".//g:trkpt", ns)
    assert len(pts) == 5
    assert float(pts[0].get("lat")) == pytest.approx(31.90)
    assert pts[0].find("g:time", ns).text.endswith("Z")
    assert pts[0].find("g:ele", ns).text == "100.0"
    assert root.find(".//g:name", ns).text == "4X1ABC"


def test_export_geojson(loc):
    _track(loc)
    body, ctype = loc.export("4X1ABC", "geojson")
    assert ctype == "application/geo+json"
    gj = json.loads(body)
    assert gj["type"] == "FeatureCollection"
    line = gj["features"][0]
    assert line["geometry"]["type"] == "LineString"
    assert len(line["geometry"]["coordinates"]) == 5
    assert line["geometry"]["coordinates"][0] == [35.0, 31.9]          # GeoJSON is lon, lat
    assert sum(1 for f in gj["features"] if f["geometry"]["type"] == "Point") == 5


def test_export_csv(loc):
    _track(loc)
    body, ctype = loc.export("4X1ABC", "csv")
    assert ctype == "text/csv"
    rows = list(csv.DictReader(io.StringIO(body)))
    assert len(rows) == 5
    assert set(rows[0]) == {"time_utc", "lat", "lon", "alt_m", "speed_mps", "course_deg", "accuracy_m", "source",
                            "fix_time_known", "simulated"}
    assert float(rows[4]["lat"]) == pytest.approx(31.904)
    assert rows[0]["fix_time_known"] == "1"


def test_export_unknown_format(loc):
    with pytest.raises(LocationError):
        loc.export("4X1ABC", "kml")


def test_track_window(loc):
    now = _track(loc)
    assert len(loc.track("4X1ABC", since=now - 85)) == 3
    assert len(loc.track("4X1ABC", until=now - 85)) == 2
