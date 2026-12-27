# SPDX-License-Identifier: MIT
"""S8-22, contract C13 (docs/fp31/LOCATION_POLICY.md): the location service, the telemetry card and the lab while storing is off,
and for a station that says no. Written by S7 for S6's part."""
from __future__ import annotations

import re
import time

import pytest
from vgw_fakes import location_rx_frame as pos

from m17link.location_policy import withhold
from m17link.telemetry import labstats
from m17link.telemetry import measure as M
from m17link_vgw import fieldtelemetry
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.lab.service import LabService
from m17link_vgw.lab.store import LabError, LabStore

SID = "4X1ABC"
PLACE = r"(?<!\d{8})(?<!\d\d:\d\d:)(?:31\.51|34\.53)"      # and not the seconds of a time


@pytest.fixture
def gw(make_cfg):
    g = Gateway(make_cfg("live", gateway={"latitude": 31.9, "longitude": 35.0}))
    yield g
    g.db.close()


def rows(g):
    return g.db.scalar("SELECT COUNT(*) FROM positions")


def test_the_newest_is_live_and_nothing_is_stored(gw):
    seen = []
    gw.location.hooks.append(lambda sid, p: seen.append(p["lat"]))
    assert gw.location.ingest(pos(SID, 31.91, 35.01, age=20))["lat"] == 31.91
    assert gw.location.ingest(pos(SID, 31.92, 35.02, age=5))["lat"] == 31.92
    assert gw.location.ingest(pos(SID, 31.93, 35.03, age=12))["out_of_order"] is True         # late: neither current nor kept
    p = gw.location.current(SID)
    assert p["lat"] == 31.92 and p["status"] == "valid" and p["distance_m"] > 0
    assert gw.location.track(SID) == [] and rows(gw) == 0 and seen == [31.91, 31.92]
    c = gw.location.counters
    assert (c["stored"], c["not_stored"], c["out_of_order"]) == (0, 3, 1)


def test_a_repeat_is_known_without_storing(gw):
    f = pos(SID, 31.91, 35.01, age=5)
    assert gw.location.ingest(f) and gw.location.ingest(f) is None
    assert gw.location.counters["duplicates"] == 1


def test_a_report_stored_before_the_switch_is_a_repeat_after_it(gw):
    gw.set_location_switch("store_history", True, "test")
    f = pos(SID, 31.91, 35.01, age=5)
    assert gw.location.ingest(f)
    gw.set_location_switch("store_history", False, "test")
    assert gw.location.ingest(f) is None and gw.location.counters["duplicates"] == 1 and rows(gw) == 1


def test_switching_keeps_what_there_is_and_the_newest_is_shown(gw):
    gw.set_location_switch("store_history", True, "test")
    gw.location.ingest(pos(SID, 31.91, 35.01, age=30))
    gw.set_location_switch("store_history", False, "test")
    gw.location.ingest(pos(SID, 31.92, 35.02, age=20))
    assert gw.location.current(SID)["lat"] == 31.92 and [p["lat"] for p in gw.location.track(SID)] == [31.91]
    gw.set_location_switch("store_history", True, "test")
    gw.location.ingest(pos(SID, 31.93, 35.03, age=10))
    assert gw.location.current(SID)["lat"] == 31.93 and [p["lat"] for p in gw.location.track(SID)] == [31.91, 31.93]


def test_a_station_that_says_no_is_live_only_and_its_history_is_not_shown(gw):
    gw.set_location_switch("store_history", True, "test")
    gw.location.ingest(pos(SID, 31.91, 35.01, age=30))
    gw.stations.update(SID, {"allow_location": False})
    st, = [s for s in gw.location.all_current() if s["station_id"] == SID]
    assert st["position"] is None and st["position_withheld"] is True
    assert gw.location.track(SID) == [] and rows(gw) == 1                                      # hidden, not deleted
    assert all(p["distance_m"] is None for p in fieldtelemetry.history(gw, SID)["points"])
    assert fieldtelemetry.link_quality(gw, SID)["features"] == []
    assert fieldtelemetry.predicted(gw, SID)["reason"] == "position_withheld"
    gw.location.ingest(pos(SID, 31.92, 35.02, age=5))
    st, = [s for s in gw.location.all_current() if s["station_id"] == SID]
    assert st["position"]["lat"] == 31.92 and "position_withheld" not in st and rows(gw) == 1
    gw.stations.update(SID, {"allow_location": True})
    assert [p["lat"] for p in gw.location.track(SID)] == [31.91]


def test_the_telemetry_card_uses_the_live_position(gw):
    f = pos(SID, 31.92, 35.02, age=5)
    f.signal.rssi_dbm, f.signal.rssi_basis = -97.0, "measured"
    gw.location.ingest(f)
    c = fieldtelemetry.card(gw, SID)
    assert c["reports"] == 1 and c["distance_m"]["available"] and c["position_status"]["value"] == "valid" and c["rssi_dbm"]["value"] == -97.0
    assert len(fieldtelemetry.history(gw, SID)["points"]) == 1 and rows(gw) == 0


# ---- the lab ------------------------------------------------------------------------------------------------------------
def _record(i, t, lat=31.5125, lon=34.5375):
    return M.Record(event_id=f"r{i}", experiment_id="x", type="position", utc=t, observer="A", callsign=SID, source="test",
                    position=M.position(lat + i / 1000, lon, at=t, fix_time=t, accuracy_m=5.0, source="gps"))


def _lab(tmp_path, may, **kw):
    st = LabStore(tmp_path / "lab.sqlite3", min_free_bytes=0, may_store_position=may)
    if not st.list():
        st.create("x", 1.0, {"name": "x"})
    return st, LabService(st, **kw)


def test_the_lab_writes_no_coordinate_and_says_how_many(tmp_path):
    now, on = time.time(), {"v": False}
    st, sv = _lab(tmp_path, lambda _c: on["v"])
    out = st.add([_record(i, now - 10 + i) for i in range(4)])
    assert out["positions_withheld"] == 4 and out["added"] == 4
    st.close()
    assert not [f for f in tmp_path.rglob("*") if f.is_file() and re.search(PLACE.encode(), f.read_bytes())]
    st, sv = _lab(tmp_path, lambda _c: on["v"])
    assert labstats.position_delivery(list(st.records("x")))["k"] == 4                                # that they arrived is still counted
    m = sv.map("x")
    assert m["routes"]["A"] == [] and m["not_stored"] == 4 and m["points"] == []
    on["v"] = True                                                                              # the same report again is a repeat
    out = st.add([_record(0, now - 10)])
    assert (out["duplicate"], out["conflict"]) == (1, 0)
    assert st.add([_record(9, now)])["positions_withheld"] == 0 and len(sv.map("x")["routes"]["A"]) == 1
    assert len(list(st.records("x"))) == 5
    st.close()


def test_the_lab_under_the_display_and_export_switches(tmp_path):
    now, sw = time.time(), {"show": True, "export": False}
    st, sv = _lab(tmp_path, lambda _c: True, may_show=lambda: sw["show"], may_export=lambda: sw["export"])
    st.add([_record(i, now - 10 + i) for i in range(4)])
    body, _ = sv.export("x", "csv", True)
    assert not re.search(PLACE, body)
    p = sv.export_preview("x", True)
    assert (p["with_coordinates"], p["coordinates_withheld"], p["positions_allowed"]) == (0, 4, False)
    with pytest.raises(LabError) as e:
        sv.export("x", "gpx", True)
    assert e.value.code == "location_export_off" and e.value.status == 409
    sw["export"] = True
    assert "31.51" in sv.export("x", "csv", True)[0] and not re.search(PLACE, sv.export("x", "csv", False)[0])
    assert "<trkpt" in sv.export("x", "gpx", True)[0]
    shown = sv.map("x")
    sw["show"] = False
    hidden = sv.map("x")
    assert hidden["position_withheld"] is True and set(shown) <= set(hidden) and set(shown["policy"]) == set(hidden["policy"])
    assert "31.5" not in str(withhold(hidden)) and "31.51" in str(shown)
    st.close()
