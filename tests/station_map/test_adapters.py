# SPDX-License-Identifier: MIT
import io
import json
import struct
from pathlib import Path

import pytest
from .conftest import T0, ev

from m17link_station_map.adapters import m17
from m17link_station_map.adapters.replay import ReplayAdapter
from m17link_station_map.adapters.studio import contact_event
from m17link_station_map.validation import validate_event

VECTORS = Path(__file__).resolve().parents[2] / "tests" / "vectors" / "m17l_vd_vectors.json"


def test_vd_location_matches_shared_vector():
    """The repository's shared VD vector (read only) decodes to the values the firmware encoded."""
    vec = next(v for v in json.loads(VECTORS.read_text())["vectors"] if v["name"] == "location")
    body = bytes.fromhex(vec["body"])
    lat_e7, lon_e7, alt, flags = struct.unpack(">iihB", body)
    d = m17.decode_vd_location(body)
    assert d["latitude"] == lat_e7 / 1e7 and d["longitude"] == lon_e7 / 1e7
    assert d["altitude_m"] == (alt if flags & 1 else None) and d["fix_time"] is None and d["version"] == 1


def test_vd_event_has_no_invented_fix_time():
    body = struct.pack(">iihB", 306100000, 348000000, 0, 0)
    e = m17.vd_location_event(body, callsign="SIM-A01", source="sdr-rsp1a", received_time=T0, receiver_id="rx1",
                              rssi_dbm=-97.5, message_id=7)
    r = validate_event(e, now=T0)
    assert r.ok and r.event.fix_time is None and r.event.altitude_m is None and r.event.consent_state == "shared"
    assert r.event.has_position and e["protocol"] == "m17-vd-location-v1"


def test_vd_v2_proposal_and_fixed_position():
    body = struct.pack(">iihB", 306100000, 348000000, 512, 1) + struct.pack(">IB", int(T0) - 3, 0)
    e = m17.vd_location_event(body, callsign="SIM-A01", source="sdr", received_time=T0)
    r = validate_event(e, now=T0)
    assert r.event.fix_time == int(T0) - 3 and r.event.altitude_m == 512
    fixed = struct.pack(">iihB", 306100000, 348000000, 0, 0) + struct.pack(">IB", 0, 1)
    r = validate_event(m17.vd_location_event(fixed, callsign="SIM-A01", source="sdr", received_time=T0), now=T0)
    assert not r.event.has_position  # a typed-in position is never shown as a GPS fix


@pytest.mark.parametrize("body", [b"", b"\x00" * 10, struct.pack(">iihB", 900000001, 0, 0, 0),
                                  struct.pack(">iihB", 0, -1800000001, 0, 0)])
def test_vd_bad_bodies(body):
    with pytest.raises(m17.FormatError):
        m17.decode_vd_location(body)


def test_meta_gnss_validity_bits():
    g = {"validity": 8, "lat_deg": 30.6, "lon_deg": 34.8, "alt_m": 400, "speed_kmh": 12, "bearing": 90, "radius_log2": 3}
    e = m17.meta_gnss_event(g, callsign="SIM-A01", source="sdr", received_time=T0)
    assert e["latitude"] == 30.6 and e["altitude_m"] is None and e["speed_kmh"] is None and e["accuracy_m"] is None
    e = m17.meta_gnss_event({**g, "validity": 15}, callsign="SIM-A01", source="sdr", received_time=T0)
    assert e["altitude_m"] == 400 and e["heading_deg"] == 90.0 and e["accuracy_m"] == 8.0
    e = m17.meta_gnss_event({**g, "validity": 0}, callsign="SIM-A01", source="sdr", received_time=T0)
    assert e["latitude"] is None and e["fix_valid"] is False


def test_studio_contact_event():
    e = contact_event("SIM-A01", 30.6, 34.8, received_time=T0)
    assert validate_event(e, now=T0).event.has_position
    e = contact_event("SIM-A01", None, None, received_time=T0)
    r = validate_event(e, now=T0)
    assert r.ok and not r.event.has_position and r.event.consent_state == "unknown"


def test_replay_adapter_relabels_and_counts_bad_lines(engine):
    lines = [json.dumps(ev(source="sdr-x")), "{bad", "", json.dumps(ev(callsign="SIM-B02"))]
    ad = ReplayAdapter(io.StringIO("\n".join(lines)), keep_times=True)  # test clock is fixed
    out = []
    stats = ad.run(lambda evs: out.extend(engine.ingest_many(evs)))
    assert stats == {"lines": 4, "sent": 2, "bad_lines": 1}
    assert [r.outcome for r in out] == ["position", "position"]


def test_replay_adapter_realtime_pacing():
    import time
    lines = [json.dumps(ev(t=T0 + i)) for i in range(3)]
    ad = ReplayAdapter(io.StringIO("\n".join(lines)), realtime=True, speed=10, keep_times=True)
    t0 = time.monotonic()
    ad.run(lambda evs: None)
    assert 0.15 < time.monotonic() - t0 < 1.0


def test_position_without_fix_time_is_never_current(cfg, clock):
    from m17link_station_map.engine import Engine
    from m17link_station_map.store import Store
    cfg.allowed_sources = ["sdr-rsp1a"]
    eng = Engine(cfg, Store(cfg.db_path), clock=clock)
    body = struct.pack(">iihB", 306100000, 348000000, 0, 0)
    ev = m17.vd_location_event(body, callsign="SIM-A01", source="sdr-rsp1a", received_time=clock())
    assert eng.ingest_many([ev])[0].outcome == "position"
    v = eng.view(eng.stations["M17:SIM-A01"])
    assert v["status"] == "recent" and v["fix_time_unknown"] and v["position"]["fix_time_t"] is None


def test_studio_from_contact_dates_the_position_by_its_report():
    """Phase 16D: a Studio contact gives a position event only after a location report, dated by that report."""
    import sys
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "host", "sdk", "python"))
    from m17link.messenger import Contact
    from m17link_station_map.adapters import studio
    assert studio.from_contact(Contact("4X1AAA", battery_pct=80)) is None
    assert studio.from_contact(Contact("4X1AAA", lat=31.0, lon=34.0)) is None        # position without a report time
    ev = studio.from_contact(Contact("4X1AAA", lat=-0.25, lon=34.0, loc_heard=1_800_000_000.0))
    assert ev["received_time_utc"].startswith("2027-01-15T08:00") and ev["fix_time_utc"] is None
    assert ev["latitude"] == -0.25 and ev["source"] == "studio"


def test_signal_strength_never_becomes_a_position():
    """Phase 16D: a report with a strong signal but no coordinates gives no position (nothing is derived from RSSI or
    from the receiver's own location)."""
    r = validate_event(ev(lat=None, lon=None, fix_valid=False, link_quality={"rssi_dbm": -40.0, "snr_db": 30.0},
                          receiver_id="sdr-a"), now=T0)
    assert r.ok and not r.event.has_position
    assert r.event.latitude is None and r.event.longitude is None
