# SPDX-License-Identifier: MIT
import csv
import io
import json
import xml.etree.ElementTree as ET

import pytest
from .conftest import T0, ev

from m17link_station_map import export


def pts(engine, clock):
    for i in range(4):
        clock.t = T0 + i * 10
        engine.ingest(ev(lat=30.6 + i * 0.001, lon=34.8, t=T0 + i * 10, altitude_m=500 + i))
    engine.ingest(ev(callsign="SIM-X", station_id="X-1", receiver_id="=HYPERLINK(1)", lat=10, lon=179.9995, t=T0))
    engine.ingest(ev(callsign="SIM-X", station_id="X-1", receiver_id="@rx", lat=10.001, lon=-179.9995, t=T0 + 10))
    rows = engine.store.history()
    calls = {sid: st.callsign for sid, st in engine.stations.items()}
    return rows, calls


def test_csv(engine, clock):
    rows, calls = pts(engine, clock)
    text = export.to_csv(rows, calls)
    r = list(csv.DictReader(io.StringIO(text)))
    assert len(r) == 6 and r[0]["time_utc"].endswith("Z")
    assert r[0]["latitude"].startswith("30.6") and r[0]["longitude"].startswith("34.8")
    assert {row["receiver_id"] for row in r if row["station_id"] == "X-1"} == {"'=HYPERLINK(1)", "'@rx"}
    assert any(row["longitude"].startswith("-179.99") for row in r)  # numbers are never quoted


def test_geojson_order_and_antimeridian(engine, clock):
    rows, calls = pts(engine, clock)
    gj = json.loads(export.to_geojson(rows, calls))
    tracks = [f for f in gj["features"] if f["properties"]["kind"] == "track"]
    a = next(f for f in tracks if f["properties"]["station_id"] == "M17:SIM-A01")
    assert a["geometry"]["type"] == "LineString"
    lon, lat, alt = a["geometry"]["coordinates"][0]
    assert (lon, lat, alt) == (34.8, 30.6, 500)  # GeoJSON: longitude first
    x = next(f for f in tracks if f["properties"]["station_id"] == "X-1")
    assert x["geometry"]["type"] == "MultiLineString"  # split at the antimeridian
    for part in x["geometry"]["coordinates"]:
        assert all(-180 <= c[0] <= 180 for c in part)


def test_gpx_and_kml_parse(engine, clock):
    rows, calls = pts(engine, clock)
    g = ET.fromstring(export.to_gpx(rows, calls))
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    trkpts = g.findall(".//g:trkpt", ns)
    assert len(trkpts) == 6 and trkpts[0].get("lat").startswith("30.6") and trkpts[0].find("g:time", ns).text.endswith("Z")
    k = ET.fromstring(export.to_kml(rows, calls))
    coords = k.find(".//{http://www.opengis.net/kml/2.2}LineString/{http://www.opengis.net/kml/2.2}coordinates").text
    assert coords.split()[0].startswith("34.8")  # KML: longitude first


def test_json_roundtrip(engine, clock, cfg):
    rows, calls = pts(engine, clock)
    data = export.to_json(rows, calls).encode()
    events, errors = export.parse_import(data, "x.json")
    assert not errors and len(events) == 6
    assert all(e["source"] == "file-replay" for e in events)
    engine.delete_history()
    res = engine.ingest_many(events)
    assert {r.outcome for r in res} <= {"duplicate", "position", "late"}


@pytest.mark.parametrize("payload,name", [
    (b"\xff\xfe\x00garbage", "a.jsonl"), (b"[1,2,", "a.json"), (b"x" * (export.MAX_IMPORT_BYTES + 1), "a.jsonl"),
    (b"a,b\n1,2\n", "a.csv"),
])
def test_malformed_files_refused(payload, name):
    with pytest.raises(export.ImportError_):
        export.parse_import(payload, name)


def test_malformed_lines_counted_not_fatal():
    good = json.dumps(ev())
    data = "\n".join([good, "{not json", '{"a": NaN}', "[]", good, "{" * 50 + "}" * 50]).encode()
    events, errors = export.parse_import(data, "a.jsonl")
    assert len(events) == 2 and len(errors) == 4


def test_csv_import(engine, clock):
    rows, calls = pts(engine, clock)
    events, errors = export.parse_import(export.to_csv(rows, calls).encode(), "x.csv")
    assert not errors and len(events) == 6
    assert {e["receiver_id"] for e in events if e["station_id"] == "X-1"} == {"=HYPERLINK(1)", "@rx"}
