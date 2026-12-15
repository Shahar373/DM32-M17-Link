# SPDX-License-Identifier: MIT
"""Regression tests for the one-station-one-marker rule, deduplication and ordering."""
from .conftest import T0, ev

from m17link_station_map.engine import Engine
from m17link_station_map.store import Store


def test_channel_change_updates_the_same_marker(engine, clock):
    r1 = engine.ingest(ev(channel="CH1-433.475", frequency_hz=433475000, t=T0))
    clock.t = T0 + 10
    r2 = engine.ingest(ev(lat=30.62, channel="CH2-145.375", frequency_hz=145375000, t=T0 + 10))
    assert r1.station_id == r2.station_id == "M17:SIM-A01"
    assert len(engine.stations) == 1
    st = engine.stations["M17:SIM-A01"]
    assert st.position.latitude == 30.62
    assert st.last_channel == "CH2-145.375" and st.last_frequency_hz == 145375000
    assert set(st.channels) == {"CH1-433.475", "CH2-145.375"}
    # one track: both points belong to the same station
    hist = engine.store.history("M17:SIM-A01")
    assert [h["lat"] for h in hist] == [30.61, 30.62]
    assert {h["channel"] for h in hist} == {"CH1-433.475", "CH2-145.375"}


def test_receiver_change_updates_the_same_marker(engine, clock):
    engine.ingest(ev(receiver_id="rx-north", t=T0))
    clock.t = T0 + 5
    engine.ingest(ev(lat=30.615, receiver_id="rx-south", t=T0 + 5))
    assert list(engine.stations) == ["M17:SIM-A01"]
    st = engine.stations["M17:SIM-A01"]
    assert st.last_receiver == "rx-south" and set(st.receivers) == {"rx-north", "rx-south"}


def test_snapshot_has_one_entry_per_station_across_many_channels(engine, clock):
    for i in range(50):
        clock.t = T0 + i
        engine.ingest(ev(callsign=f"SIM-{i % 5:03d}", lat=30 + i * 1e-3, channel=f"CH{i % 7}",
                         receiver_id=f"rx{i % 3}", t=T0 + i))
    snap = engine.snapshot()
    assert len(snap) == 5
    assert len({s["station_id"] for s in snap}) == 5


def test_callsign_case_and_whitespace_map_to_one_station(engine):
    engine.ingest(ev(callsign=" sim-a01 "))
    engine.ingest(ev(callsign="SIM-A01", t=T0 + 1))
    assert list(engine.stations) == ["M17:SIM-A01"]


def test_explicit_station_id_is_independent_of_callsign_change(engine, clock):
    engine.ingest(ev(callsign="SIM-A01", station_id="radio-0001", t=T0))
    clock.t = T0 + 20
    engine.ingest(ev(callsign="SIM-A01/P", station_id="radio-0001", t=T0 + 20))
    assert list(engine.stations) == ["RADIO-0001"]
    st = engine.stations["RADIO-0001"]
    assert st.callsign == "SIM-A01/P" and st.callsign_history == ["SIM-A01"]


def test_multi_receiver_duplicate_is_merged(engine):
    a = engine.ingest(ev(receiver_id="rx-1", event_id="e1"))
    b = engine.ingest(ev(receiver_id="rx-2", event_id="rx2-own-id"))  # same fix, other receiver's own id
    c = engine.ingest(ev(receiver_id="rx-3", event_id="e1"))           # same event id
    assert [a.outcome, b.outcome, c.outcome] == ["position", "duplicate", "duplicate"]
    st = engine.stations["M17:SIM-A01"]
    assert set(st.receivers) == {"rx-1", "rx-2", "rx-3"}
    assert len(engine.store.history("M17:SIM-A01")) == 1
    assert engine.counters["duplicates"] == 2


def test_duplicate_without_any_identifier_from_two_receivers(engine):
    base = ev(receiver_id="rx-1")
    for k in ("fix_time_utc",):
        base.pop(k)
    a = engine.ingest(base)
    b = engine.ingest(dict(base, receiver_id="rx-2"))
    c = engine.ingest(dict(base, receiver_id="rx-1"))  # same receiver again: a new report, not a duplicate
    assert [a.outcome, b.outcome, c.outcome] == ["position", "duplicate", "position"]


def test_duplicate_detected_after_restart(cfg, clock):
    s = Store(cfg.db_path)
    e = Engine(cfg, s, clock=clock)
    e.ingest(ev(event_id="persist-1"))
    s.close()
    s2 = Store(cfg.db_path)
    e2 = Engine(cfg, s2, clock=clock)
    assert e2.ingest(ev(event_id="persist-1", receiver_id="rx-9")).outcome == "duplicate"
    assert len(e2.stations) == 1
    s2.close()


def test_out_of_order_never_moves_marker_back(engine, clock):
    clock.t = T0 + 60
    engine.ingest(ev(lat=30.70, t=T0 + 60))
    r = engine.ingest(ev(lat=30.60, t=T0 + 30, received_time_utc=None))  # older fix arriving late
    assert r.outcome == "late"
    assert engine.stations["M17:SIM-A01"].position.latitude == 30.70
    hist = engine.store.history("M17:SIM-A01")
    assert [h["lat"] for h in hist] == [30.60, 30.70]  # history ordered by fix time
    assert [h["late"] for h in hist] == [1, 0]


def test_no_fix_keeps_last_valid_position_and_marks_it(engine, clock):
    engine.ingest(ev(lat=30.61))
    clock.t = T0 + 5
    r = engine.ingest(ev(lat=None, lon=None, fix_valid=False, t=T0 + 5))
    assert r.outcome == "no_fix"
    v = engine.view(engine.stations["M17:SIM-A01"])
    assert v["status"] == "no_fix" and v["position"]["lat"] == 30.61
    clock.t = T0 + 10
    engine.ingest(ev(lat=30.62, t=T0 + 10))  # GPS recovery
    assert engine.view(engine.stations["M17:SIM-A01"])["status"] == "current"


def test_radio_reboot_sequence_reset_is_not_a_duplicate(engine, clock):
    engine.ingest(ev(boot_id="b1", sequence=41, t=T0))
    clock.t = T0 + 30
    r = engine.ingest(ev(lat=30.63, boot_id="b2", sequence=1, t=T0 + 30))
    assert r.outcome == "position"
    st = engine.stations["M17:SIM-A01"]
    assert st.counters["restarts"] == 1 and st.position.latitude == 30.63
    assert engine.ingest(ev(lat=30.63, boot_id="b2", sequence=1, t=T0 + 30)).outcome == "duplicate"


def test_status_ages(engine, clock):
    engine.ingest(ev())
    st = engine.stations["M17:SIM-A01"]
    for dt, want in [(0, "current"), (29, "current"), (30, "recent"), (119, "recent"), (120, "stale"),
                     (599, "stale"), (600, "old"), (86400, "old")]:
        clock.t = T0 + dt
        assert engine.view(st)["status"] == want, dt


def test_delayed_report_shows_its_real_age(engine, clock):
    clock.t = T0 + 300
    engine.ingest(ev(t=T0, received_time_utc=None))  # fix five minutes old on arrival
    v = engine.view(engine.stations["M17:SIM-A01"])
    assert v["status"] == "stale" and 299 <= v["position_age_s"] <= 301


def test_never_reported_position(engine):
    engine.ingest(ev(lat=None, lon=None, fix_valid=None))
    assert engine.view(engine.stations["M17:SIM-A01"])["status"] == "never"


def test_merge_station_identity_change(engine, clock):
    engine.ingest(ev(callsign="SIM-OLD", channel="SIM-CH1", receiver_id="rx-a"))
    clock.t = T0 + 5
    engine.ingest(ev(callsign="SIM-NEW", lat=30.7, t=T0 + 5, channel="SIM-CH2"))
    assert engine.merge_station("M17:SIM-OLD", "M17:SIM-NEW")
    assert list(engine.stations) == ["M17:SIM-NEW"]
    n = engine.stations["M17:SIM-NEW"]
    assert set(n.channels) == {"SIM-CH1", "SIM-CH2"} and "rx-a" in n.receivers and n.callsign_history == ["SIM-OLD"]
    clock.t = T0 + 10
    engine.ingest(ev(callsign="SIM-OLD", lat=30.8, t=T0 + 10))  # old identity reports again: same marker
    assert list(engine.stations) == ["M17:SIM-NEW"]
    assert engine.stations["M17:SIM-NEW"].position.latitude == 30.8


def test_no_fix_in_the_same_batch_and_millisecond_wins_over_the_fix(engine):
    """A position and then a no-fix report with the same receive time (one batch): the later report decides."""
    res = engine.ingest_many([ev(callsign="SIM-A01"), ev(callsign="SIM-A01", lat=None, lon=None, fix_valid=False)])
    assert [r.outcome for r in res] == ["position", "no_fix"]
    v = engine.view(engine.stations["M17:SIM-A01"])
    assert v["status"] == "no_fix" and v["position"] is not None
    res = engine.ingest_many([ev(callsign="SIM-A01", lat=30.7, t=T0 + 1)])
    assert engine.view(engine.stations["M17:SIM-A01"])["status"] == "current"


def test_dedupe_memory_is_bounded_and_database_still_catches_duplicates(engine, clock, monkeypatch):
    from m17link_station_map import engine as engmod
    monkeypatch.setattr(engmod, "SEEN_MEMORY_MAX", 50)
    for i in range(200):
        clock.t = T0 + i
        engine.ingest(ev(callsign=f"SIM-{i % 20:03d}", lat=30 + i * 1e-4, t=T0 + i, event_id=f"e{i}"))
    assert len(engine._seen) <= 50
    clock.t = T0 + 300
    engine.maintenance()                 # memory keeps only the last SEEN_MEMORY_S seconds
    assert len(engine._seen) <= 50 and all(v[1] >= T0 + 300 - engmod.SEEN_MEMORY_S for v in engine._seen.values())
    # e3 left memory long ago, but the database still knows it
    r = engine.ingest(ev(callsign="SIM-003", lat=30 + 3e-4, t=T0 + 3, event_id="e3", receiver_id="rx-late"))
    assert r.outcome == "duplicate"
