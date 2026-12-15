# SPDX-License-Identifier: MIT
import json

import pytest
from .conftest import T0, ev

from m17link_station_map.validation import parse_json_event, validate_event


def v(d, now=T0):
    return validate_event(d, now=now)


def codes(r):
    return [c for c, _ in r.errors]


@pytest.mark.parametrize("lat,lon,code", [
    (91, 10, "latitude_out_of_range"), (-90.0001, 10, "latitude_out_of_range"),
    (10, 180.5, "longitude_out_of_range"), (10, -181, "longitude_out_of_range"),
    (10, None, "coordinate_incomplete"), ("30.1", 34, "latitude_type"), (True, 34, "latitude_type"),
])
def test_invalid_coordinates_rejected(lat, lon, code):
    r = v(ev(lat=lat, lon=lon, fix_valid=True))
    assert not r.ok and codes(r) == [code]


def test_non_finite_rejected_by_parser():
    with pytest.raises(ValueError):
        parse_json_event('{"latitude": NaN}')
    with pytest.raises(ValueError):
        parse_json_event('{"latitude": Infinity}')


def test_invalid_json_and_limits():
    for bad in ["", "{", "[1,2]", '"text"', "{" * 10 + "}" * 10, "x" * 9000]:
        with pytest.raises(ValueError):
            parse_json_event(bad)


def test_poles_and_antimeridian_accepted():
    for lat, lon in [(90, 0), (-90, 179.9), (0.5, 180), (-12, -180)]:
        r = v(ev(lat=lat, lon=lon))
        assert r.ok, r.errors
    assert v(ev(lat=1, lon=180)).event.longitude == -180.0


def test_null_island_is_not_a_sentinel_and_is_flagged():
    r = v(ev(lat=0.0, lon=0.0))
    assert r.ok and "null_island" in r.warnings
    assert r.event.latitude is None and not r.event.has_position


def test_coordinates_without_valid_fix_are_discarded():
    for fv in (False, None):
        r = v(ev(fix_valid=fv))
        assert r.ok and r.event.latitude is None and "coordinates_without_valid_fix" in r.warnings


def test_missing_values_stay_unavailable():
    r = v(ev())
    e = r.event
    assert e.altitude_m is None and e.speed_kmh is None and e.heading_deg is None
    assert e.battery_percent is None and e.link_quality is None and e.accuracy_m is None


def test_secondary_out_of_range_dropped_not_clamped():
    r = v(ev(altitude_m=99999, speed_kmh=-3, heading_deg=400, battery_percent=140,
             link_quality={"rssi_dbm": 50, "snr_db": 12.5}))
    e = r.event
    assert e.altitude_m is None and e.speed_kmh is None and e.heading_deg is None and e.battery_percent is None
    assert e.link_quality.rssi_dbm is None and e.link_quality.snr_db == 12.5
    assert {"altitude_m_out_of_range", "speed_kmh_out_of_range", "heading_deg_out_of_range",
            "battery_percent_out_of_range", "rssi_dbm_out_of_range"} <= set(r.warnings)


def test_heading_360_is_north():
    assert v(ev(heading_deg=360)).event.heading_deg == 0.0


def test_timezone_offsets_normalise_to_utc():
    a = v(ev(fix_time_utc="2026-05-28T23:26:40+03:00")).event
    b = v(ev(fix_time_utc="2026-05-28T20:26:40Z")).event
    c = v(ev(fix_time_utc="2026-05-28T15:26:40-05:00")).event
    assert a.fix_time == b.fix_time == c.fix_time == T0


def test_naive_timestamp_is_not_guessed():
    r = v(ev(fix_time_utc="2026-05-28T20:26:40"))
    assert r.ok and r.event.fix_time is None and "fix_time_timestamp_no_timezone" in r.warnings
    r = v(ev(received_time_utc="2026-05-28T20:26:40"))
    assert not r.ok and codes(r) == ["received_timestamp_no_timezone"]


def test_future_fix_time_untrusted():
    r = v(ev(fix_time_utc="2026-05-28T21:26:40Z"))  # one hour ahead of reception: radio clock wrong
    assert r.ok and r.event.fix_time is None and "fix_time_untrusted" in r.warnings
    assert r.event.has_position


def test_position_age_gives_fix_time():
    r = v(ev(fix_time_utc=None, position_age_s=12))
    assert r.event.fix_time == T0 - 12


def test_identity_and_schema_required():
    assert codes(v({"schema_version": "m17link.location.v1", "source": "x"})) == ["identity_missing"]
    assert codes(v(dict(ev(), schema_version="m17link.location.v2"))) == ["schema_version"]
    assert codes(v(dict(ev(), source=""))) == ["source_missing"]
    assert codes(v(dict(ev(), callsign="BAD CALL!"))) == ["callsign_format"]
    assert codes(v(dict(ev(), consent_state="maybe"))) == ["consent_state"]
    assert codes(v("not an object")) == ["not_object"]


def test_example_events_validate():
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "station_map" / "examples" / "events.jsonl"
    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) >= 5
    for ln in lines:
        r = validate_event(parse_json_event(ln), now=T0 + 10**6)
        assert r.ok, (ln, r.errors)


def test_json_schema_matches_known_fields():
    from pathlib import Path

    from m17link_station_map.validation import KNOWN_FIELDS
    p = Path(__file__).resolve().parents[2] / "station_map" / "m17link_station_map" / "schema" / \
        "m17link.location.v1.schema.json"
    schema = json.loads(p.read_text(encoding="utf-8"))
    assert set(schema["properties"]) == KNOWN_FIELDS
