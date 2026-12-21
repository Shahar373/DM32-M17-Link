# SPDX-License-Identifier: MIT
"""RC2.2 telemetry (m17link.telemetry): HOST + SYNTHETIC + SIMULATION. Nothing here transmits.

Scenarios: stationary, walking, vehicle, GPS loss, delayed, duplicate and out-of-order reports, missing reception
metadata, Location v2 offline layouts, exports (and the Station Map import), alerts and the reporting study."""
import json
import math
import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "station_map")]

from m17link import kiss as K  # noqa: E402
from m17link import location as L  # noqa: E402
from m17link import vdata as V  # noqa: E402
from m17link.bearer import make_lsf  # noqa: E402
from m17link.client import RxPacket  # noqa: E402
from m17link.position_rx import PositionReceiver  # noqa: E402
from m17link.telemetry import alerts as A  # noqa: E402
from m17link.telemetry import demo, export, geo, locv2, sim  # noqa: E402
from m17link.telemetry.linkq import LinkQualityHistory  # noqa: E402
from m17link.telemetry.model import (MEASURED, REMOTE, TelemetryError, TelemetryStore,  # noqa: E402
                                     from_inbound_position, from_location_event, make)

T0 = 1_798_000_000.0
LAT, LON = 32.0, 34.9


def pkt(body: bytes, vid=7, src="N0PEER"):
    m = V.Message(V.LOCATION, body, vid)
    return RxPacket(port=1, data=b"\x00" + m.encode(loc_v2=len(body) == 16),
                    lsf=make_lsf("@ALL", src, stream=False, data_type=1, can=0), crc_ok=True)


def rec(t, lat=LAT, lon=LON, st="N0FIELD", **kw):
    return make(st, t + kw.pop("rx_delay", 1.0), latitude=lat, longitude=lon, fix_time=kw.pop("fix_time", t), **kw)


def step(lat, lon, course, d):
    return sim._move(lat, lon, course, d)


# ---- normalized model --------------------------------------------------------------------------------------------
def test_vd_v1_inbound_position_invents_nothing_and_keeps_times_apart():
    r = PositionReceiver(clock=lambda: T0)
    r.feed(pkt(locv2.encode("v1", LAT, LON)))
    out = r.feed(K.RxMeta(seq=1, kind=K.META_PACKET, ref=3, rssi_dbm=-97, quality=None, can=0, crc_ok=True,
                          location_vd=True))
    t = from_inbound_position(out[0])
    assert (t.fix_time, t.fix_valid, t.altitude_m, t.speed_mps, t.satellites, t.battery_pct) == (None,) * 6
    assert t.received_time == pytest.approx(T0) and t.fix_time is None          # receive time is never a fix time
    assert t.rssi_dbm == -97 and t.label("rssi_dbm") == MEASURED and t.reception_source == "local_rx_meta"
    assert t.quality is None and "quality" not in dict(t.provenance)
    assert t.label("latitude") == "DECLARED" and t.message_id == "vd:N0PEER:7"


def test_inbound_without_rx_meta_has_no_reception_measurement():
    r = PositionReceiver(clock=lambda: T0)
    r.feed(pkt(L.encode_vd_location_v2(LAT, LON, fix_time=T0 - 30, source="gps", fix_dimension=3)))
    t = from_inbound_position(r.flush()[0])
    assert t.reception_source is None and t.rssi_dbm is None
    assert t.fix_time == T0 - 30 and t.fix_valid is True and t.label("fix_time") == "DECLARED"


def test_location_event_round_trip_and_remote_metadata_is_labelled_remote():
    ev = L.vd_location_event(L.decode_vd_location(locv2.encode("v1", LAT, LON)), callsign="N0PEER",
                             source="dm32-gateway", received_time=T0, rssi_dbm=-90.0, message_id=4)
    t = from_location_event(ev)
    assert t.label("rssi_dbm") == MEASURED and t.fix_time is None
    ev2 = dict(ev, source="aprs-bridge")
    assert from_location_event(ev2).label("rssi_dbm") == REMOTE
    back = t.to_location_event()
    assert back["fix_time_utc"] is None and back["latitude"] == LAT and back["received_time_utc"] == ev[
        "received_time_utc"]


@pytest.mark.parametrize("kw", [dict(latitude=91.0, longitude=0.0), dict(latitude=1.0), dict(course_deg=360.0),
                                dict(battery_pct=101), dict(speed_mps=-1)])
def test_invalid_values_are_refused_not_clamped(kw):
    with pytest.raises(TelemetryError):
        make("N0X", T0, **kw)


def test_store_is_bounded_and_drops_exact_duplicates():
    s = TelemetryStore(max_stations=2, per_station=3)
    for i in range(5):
        s.add(rec(T0 + i * 10, message_id=f"m{i}"))
    assert len(s.records("N0FIELD")) == 3 and s.stats.evicted_records == 2
    assert not s.add(rec(T0 + 40, message_id="m4")) and s.stats.duplicates == 1
    s.add(rec(T0, st="A"))
    s.add(rec(T0, st="B"))
    assert s.stations() == ["A", "B"] and s.stats.evicted_stations == 1


# ---- geography ---------------------------------------------------------------------------------------------------
def test_distance_and_bearing_match_the_station_map():
    from m17link_station_map import geo as sm
    for a, b in [((LAT, LON), (32.1, 35.0)), ((-33.9, 151.2), (51.5, -0.12)), ((0, 179.9), (0, -179.9)),
                 ((89.99999999, 0), (10, 10))]:
        assert geo.distance_m(*a, *b) == pytest.approx(sm.haversine_m(*a, *b), rel=1e-12)
        assert geo.distance_m(*a, *b) == pytest.approx(sm.distance_m(*a, *b), rel=5e-3)
        assert geo.bearing_deg(*a, *b) == pytest.approx(sm.bearing_deg(*a, *b), abs=1e-9)


def test_relative_cardinal_and_altitude_only_when_both_known():
    a = rec(T0, altitude_m=10.0)
    lat, lon = step(LAT, LON, 90, 1000)
    b = rec(T0, lat, lon, st="B")
    r = geo.relative(a, b)
    assert r.distance_m == pytest.approx(1000, rel=2e-3) and r.cardinal == "E" and r.altitude_diff_m is None
    assert geo.relative(a, rec(T0, lat, lon, st="B", altitude_m=25.0)).altitude_diff_m == 15.0
    assert geo.relative(a, make("C", T0, fix_valid=False)) is None
    assert geo.cardinal(None) is None and geo.cardinal(359.0) == "N" and geo.cardinal(225.0) == "SW"


def test_position_age_uses_fix_time_or_says_unknown():
    a = geo.position_age(rec(T0, rx_delay=5), T0 + 65)
    assert (a.seconds, a.basis, a.report_age_s) == (65, "fix_time", 60)
    b = geo.position_age(make("X", T0, latitude=LAT, longitude=LON), T0 + 60)
    assert b.seconds is None and b.basis == "fix_time_unknown" and b.report_age_s == 60


def _walk(speed, n=20, dt=30, course=90.0):
    lat, lon, out = LAT, LON, []
    for i in range(n):
        out.append(rec(T0 + i * dt, lat, lon, message_id=f"w{i}"))
        lat, lon = step(lat, lon, course, speed * dt)
    return out


def test_stationary_with_gps_jitter_adds_no_distance():
    pts = sim.route(seed=3)[:600]
    rs = [rec(p.t, p.jitter_lat, p.jitter_lon, message_id=f"s{i}") for i, p in enumerate(pts[::30])]
    ts = geo.track_summary(rs)
    assert ts.distance_m == 0.0 and ts.movement == "stationary" and ts.jitter == len(rs) - 1


@pytest.mark.parametrize("speed,cls", [(1.4, "walking"), (14.0, "vehicle")])
def test_walking_and_vehicle_distance_and_class(speed, cls):
    ts = geo.track_summary(_walk(speed))
    assert ts.distance_m == pytest.approx(speed * 30 * 19, rel=5e-3) and ts.movement == cls
    assert ts.time_basis == "fix_time"


def test_gps_loss_duplicates_out_of_order_and_outliers_are_handled():
    rs = _walk(1.4, n=10)
    total = geo.track_summary(rs).distance_m
    bad = list(rs)
    bad.insert(3, make("N0FIELD", T0 + 95, fix_valid=False))                      # GPS loss: declared no fix
    bad.insert(5, rs[4])                                                          # duplicate
    bad.append(rec(T0 + 100, rs[3].latitude, rs[3].longitude, rx_delay=300, message_id="late"))  # delayed
    far = step(LAT, LON, 0, 50_000)
    bad.insert(7, rec(T0 + 155, *far, message_id="jump"))                       # 50 km in seconds
    ts = geo.track_summary(bad)
    assert (ts.invalid, ts.duplicates, ts.out_of_order, ts.outliers) == (1, 1, 1, 1)
    assert ts.distance_m == pytest.approx(total)


def test_missing_fix_time_orders_by_receive_time_and_says_so():
    rs = [make("X", T0 + i * 60, latitude=LAT + i * 0.001, longitude=LON) for i in range(4)]
    ts = geo.track_summary(rs)
    assert ts.time_basis == "received_time" and ts.distance_m > 300


# ---- Location v2 offline reference -------------------------------------------------------------------------------
@pytest.mark.parametrize("v", ["v1", "B", "C1", "C2"])
def test_locv2_round_trip_and_legacy_compatibility(v):
    body = locv2.encode(v, 31.7683, 35.2137, alt_m=754, fix_time=T0 + 7, source="gps", fix_dimension=3)
    assert len(body) == locv2.LAYOUTS[v]
    d = locv2.decode(v, body, reference_time=T0 + 20)
    assert d["latitude"] == pytest.approx(31.7683) and d["altitude_m"] == 754
    assert locv2.legacy_accepts(body) is (v == "v1")            # a v1 receiver drops the others, never misreads
    if v == "v1":
        assert d["fix_time"] is None
    else:
        assert abs(d["fix_time"] - (T0 + 7)) <= (1 if v == "B" else 2)


def test_locv2_truncated_times_need_a_reference_and_resolve_across_wraps():
    b1 = locv2.encode("C1", LAT, LON, fix_time=T0)
    assert locv2.decode("C1", b1)["fix_time"] is None                         # no reference: unknown, not guessed
    assert locv2.decode("C1", b1, reference_time=T0 + 300 * 86400)["fix_time"] == T0
    midnight = math.floor(T0 / 86400) * 86400
    b2 = locv2.encode("C2", LAT, LON, fix_time=midnight - 10)
    assert locv2.decode("C2", b2, reference_time=midnight + 20)["fix_time"] == midnight - 10
    assert locv2.decode("C2", locv2.encode("C2", LAT, LON, fix_time=None), reference_time=T0)["fix_time"] is None
    with pytest.raises(L.LocationError):
        locv2.decode("C2", b2[:11] + b"\xe0" + b2[12:])


def test_locv2_costs_match_the_proposal_table():
    c = {v: locv2.cost(v) for v in locv2.LAYOUTS}
    assert (c["v1"]["vd_bytes"], c["B"]["vd_bytes"]) == (19, 24)
    assert (c["v1"]["packet_payload_bytes"], c["B"]["packet_payload_bytes"]) == (22, 27)
    assert [c[v]["data_frames"] for v in ("v1", "B", "C1", "C2")] == [1, 2, 1, 1]
    assert locv2.cost("C1", addressed=True)["data_frames"] == 2
    rows = locv2.comparison()
    assert {r["variant"]: r["on_air"] for r in rows}["v1"] == "live"
    assert not locv2.SUPPORT["satellites"] and not locv2.SUPPORT["battery"]


# ---- link quality ------------------------------------------------------------------------------------------------
def test_link_quality_needs_identity_and_keeps_local_and_remote_apart():
    h = LinkQualityHistory()
    assert h.add_record(rec(T0, message_id="a")) is None                       # no metadata
    assert h.add_record(rec(T0, rssi_dbm=-90.0, reception_source="local_rx_meta")) is None   # no identity
    h.add_unattributed(-80.0)
    assert h.refused == 3
    h.add_record(rec(T0, rssi_dbm=-90.0, reception_source="local_rx_meta", message_id="m1"))
    h.add_record(make("N0FIELD", T0, fix_valid=False, rssi_dbm=-95.0, reception_source="local_rx_meta",
                      message_id="m2"))
    h.add_remote("N0FIELD", "our:5", T0, rssi_dbm=-101.0, latitude=LAT, longitude=LON)
    h.add_remote("N0FIELD", "our:6", T0, rssi_dbm=999.0, latitude=LAT, longitude=LON)
    assert len(h.local) == 2 and len(h.remote) == 2
    m = h.map_points("local")
    assert m["coverage_inferred"] is False and len(m["features"]) == 1        # m2 had no usable position
    assert m["features"][0]["properties"]["provenance"] == "MEASURED"
    r = h.map_points("remote")
    assert len(r["features"]) == 1 and r["features"][0]["properties"]["provenance"] == "REMOTE"


# ---- exports -----------------------------------------------------------------------------------------------------
def test_csv_geojson_gpx_keep_missing_values_empty_and_carry_schema_and_units():
    rs = [rec(T0, altitude_m=12.0, satellites=7, message_id="=cmd"), make("N0FIELD", T0 + 70, latitude=LAT + 0.01,
                                                                           longitude=LON), make("N0FIELD", T0 + 80,
                                                                                                fix_valid=False)]
    c = export.to_csv(rs)
    assert c.startswith("# m17link.telemetry.v1; units:") and "'=cmd" in c
    lines = c.splitlines()
    row = dict(zip(lines[1].split(","), lines[3].split(",")))
    assert row["fix_time_utc"] == "" and row["altitude_m"] == "" and row["received_time_utc"]
    g = json.loads(export.to_geojson(rs))
    assert g["schema"] == "m17link.telemetry.v1" and g["units"]["speed_mps"] == "m/s"
    assert len([f for f in g["features"] if f["geometry"]["type"] == "Point"]) == 2
    x = export.to_gpx(rs)
    assert x.count("<trkpt") == 2 and x.count("<time>") == 1 and "<sat>7</sat>" in x


def test_station_map_import_accepts_the_location_events():
    from m17link_station_map.export import parse_import
    rs = _walk(1.4, n=5) + [make("N0FIELD", T0 + 999, fix_valid=False)]
    events, errors = parse_import(export.to_location_jsonl(rs).encode(), "t.jsonl")
    assert errors == [] and len(events) == 5


# ---- alerts ------------------------------------------------------------------------------------------------------
def _engine(**kw):
    sink = A.MockSink()
    return A.AlertEngine(A.AlertConfig(**kw), sinks=[sink]), sink


def test_alerts_are_edge_triggered_and_cover_each_condition():
    e, s = _engine(stale_after_s=120, low_battery_pct=20, distance_pair=("A", "B"), distance_m=1000)
    e.observe(rec(T0, st="A", fix_valid=True, battery_pct=50))
    e.observe(rec(T0, st="B"))
    for t in range(0, 600, 10):
        e.tick(T0 + t)                                   # stale once, not every tick
    e.observe(rec(T0 + 600, st="A", fix_valid=True, battery_pct=15))
    e.observe(rec(T0 + 610, st="A", fix_valid=True, battery_pct=14))      # still low: no new alert
    e.observe(rec(T0 + 620, *step(LAT, LON, 0, 5000), st="B"))
    e.observe(make("A", T0 + 630, fix_valid=False))       # A's position now unknown: distance neither alerts nor clears
    kinds = [(a.kind, a.station) for a in s.alerts]
    assert kinds.count(("stale_position", "A")) == 1 and ("link_restored", "A") in kinds
    assert kinds.count(("low_battery", "A")) == 1 and ("lost_fix", "A") in kinds and ("distance", "A-B") in kinds
    stale = [a for a in s.alerts if a.kind == "stale_position"][0]
    assert stale.detail["basis"] == "received_time"


def test_alert_flood_is_limited():
    e, s = _engine(stale_after_s=None, low_battery_pct=20, battery_hysteresis_pct=0, cooldown_s=0,
                   max_per_window=3, window_s=600)
    for i in range(20):
        e.observe(make(f"S{i}", T0 + i, battery_pct=5))
    assert len(s.alerts) == 3 and e.suppressed == 17
    e2, s2 = _engine(stale_after_s=None, low_battery_pct=20, battery_hysteresis_pct=0, cooldown_s=300)
    for i in range(10):                                  # toggling battery: cooldown holds it
        e2.observe(make("X", T0 + i * 10, battery_pct=5 if i % 2 == 0 else 50))
    assert len(s2.alerts) == 1


def test_missing_battery_or_position_never_alerts():
    e, s = _engine(low_battery_pct=20, distance_pair=("A", "B"), distance_m=10)
    e.observe(make("A", T0))
    e.observe(make("B", T0))
    assert s.alerts == []


# ---- reporting study and demo ------------------------------------------------------------------------------------
def test_reporting_study_is_deterministic_and_respects_the_budget():
    a, b = sim.study(seed=5, budget_per_hour=60), sim.study(seed=5, budget_per_hour=60)
    assert a == b
    by = {r["policy"]: r for r in a}
    assert all(r["reports_per_hour"] <= 61 for r in a)
    assert by["smart_sparse"]["reports"] < by["fixed_60s"]["reports"]
    assert by["smart_sparse"]["mean_error_m"] < by["fixed_300s"]["mean_error_m"]
    capped = sim.simulate(sim.Policy("smart", min_s=1, distance_m=1), sim.route(5), budget_per_hour=20)
    times = capped["report_times"]
    assert all(sum(1 for u in times if t - 3600 < u <= t) <= 20 for t in times)


def test_demo_runs_offline_and_is_reproducible(tmp_path):
    s1 = demo.run(tmp_path / "a")
    s2 = demo.run(tmp_path / "b")
    assert s1 == s2 and s1["label"] == "SYNTHETIC / SIMULATION"
    assert s1["store"]["duplicates"] == 1 and s1["track"]["out_of_order"] == 1 and s1["track"]["invalid"] == 1
    assert s1["link_quality"]["refused"] > 0 and "lost_fix:N0FIELD" in s1["alerts"]
    for f in ("telemetry.csv", "telemetry.geojson", "telemetry.gpx", "station_map_events.jsonl",
              "link_quality.geojson", "alerts.json", "location_v2_comparison.json", "reporting_study.json"):
        assert (tmp_path / "a" / f).stat().st_size > 0
    assert (tmp_path / "a" / "telemetry.csv").read_bytes() == (tmp_path / "b" / "telemetry.csv").read_bytes()


def test_package_has_no_transmit_path():
    pkg = ROOT / "host/sdk/python/m17link/telemetry"
    src = "\n".join(p.read_text() for p in pkg.glob("*.py"))
    for forbidden in ("import transport", "from ..transport", "from ..client", "KissClient", "send_", "requests",
                      "urllib", "socket", "telegram"):
        assert forbidden not in src, forbidden


def test_61_reports_under_a_60_per_hour_budget_come_from_the_route_length_and_a_half_open_window():
    """The route lasts 3720 s (62 min). A report leaves the rolling window when it is 3600 s old, so the first report
    (t0) frees its slot at exactly t0 + 3600 and the 61st goes out then. No half-open hour holds more than 60."""
    pts = sim.route(7)
    t0 = pts[0].t
    assert pts[-1].t - t0 + 1 == 3720
    ts = sim.simulate(sim.Policy("smart"), pts, budget_per_hour=60)["report_times"]
    assert len(ts) == 61 and ts[0] == t0 and ts[60] - t0 == 3600
    assert max(sum(1 for u in ts if t - 3600 < u <= t) for t in ts) == 60
    assert sum(1 for u in ts if u - t0 < 3600) == 60
