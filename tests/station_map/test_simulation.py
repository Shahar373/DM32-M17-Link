# SPDX-License-Identifier: MIT
from collections import Counter

import pytest
from .conftest import T0

from m17link_station_map import geo
from m17link_station_map.simulation.simulator import SCENARIOS, Simulator
from m17link_station_map.validation import validate_event


def run(sim, seconds, step=1.0, t0=T0):
    out = []
    t = t0
    while t < t0 + seconds:
        t += step
        out.extend((t, e) for e in sim.step(t))
    return out


def test_deterministic():
    a = [e for _, e in run(Simulator("demo", seed=7), 120)]
    b = [e for _, e in run(Simulator("demo", seed=7), 120)]
    c = [e for _, e in run(Simulator("demo", seed=8), 120)]
    assert a == b and a != c


def test_all_events_valid_and_clearly_synthetic():
    for sid in ("demo", "edge-cases", "ten"):
        for t, e in run(Simulator(sid, seed=1), 300):
            r = validate_event(e, now=t)
            assert r.ok, (e, r.errors)
            assert e["simulation"] is True and e["source"] == "simulator"
            assert e["callsign"].startswith("SIM-")


def test_no_teleporting_speed_limits():
    sim = Simulator("ten", seed=3)
    last = {}
    for t, e in run(sim, 900, step=0.5):
        if e["latitude"] is None or e["fix_time_utc"] is None:
            continue
        from m17link_station_map.timeutil import parse_utc
        ft = parse_utc(e["fix_time_utc"])
        key = e["callsign"]
        if key in last and ft - last[key][0] > 0.5:
            d = geo.distance_m(last[key][1], last[key][2], e["latitude"], e["longitude"])
            assert d / (ft - last[key][0]) < 100 / 3.6 + 5, (key, d, ft - last[key][0])
        if key not in last or ft > last[key][0]:
            last[key] = (ft, e["latitude"], e["longitude"])


def test_stations_stay_near_the_scenario_area():
    sim = Simulator("fifty", seed=2)
    run(sim, 1200, step=2)
    c = sim.scenario.center
    for s in sim.stations:
        assert geo.distance_m(c[0], c[1], s.lat, s.lon) < sim.scenario.radius_km * 1000 * 1.2


def test_demo_covers_every_behaviour():
    sim = Simulator("demo", seed=1)
    evs = run(sim, 600, step=0.5)
    by = Counter()
    seen_ids = Counter(e["event_id"] for _, e in evs)
    for t, e in evs:
        if e["fix_valid"] is False:
            by["no_fix"] += 1
        if e["receiver_id"] != "rx-sim-north" and e["callsign"] == "SIM-B02":
            by["multi_rx"] += 1
        from m17link_station_map.timeutil import parse_utc
        if parse_utc(e["received_time_utc"]) - t < -1:
            by["delayed"] += 1
    channels = {e["channel"] for _, e in evs if e["callsign"] == "SIM-C03"}
    boots = {e["boot_id"] for _, e in evs if e["callsign"] == "SIM-E05"}
    assert by["no_fix"] > 0 and by["multi_rx"] > 0 and len(channels) >= 2 and len(boots) == 2
    assert max(seen_ids.values()) == 1


def test_demo_into_engine_one_marker_per_station(engine, clock):
    sim = Simulator("demo", seed=1)
    t = T0
    for _ in range(1200):
        t += 0.5
        clock.t = t
        engine.ingest_many(sim.step(t))
    assert len(engine.stations) == 6
    assert engine.counters["duplicates"] > 0
    assert engine.counters["late"] > 0
    assert engine.counters["rejected"] == 0
    st = engine.stations["M17:SIM-C03"]
    assert len(st.channels) >= 2


@pytest.mark.parametrize("sid", ["hundred", "five-hundred", "thousand"])
def test_large_scenarios_have_unique_stations(sid):
    sim = Simulator(sid, seed=1)
    assert len({s.callsign for s in sim.stations}) == SCENARIOS[sid].stations


def test_overrides():
    sim = Simulator("ten", station_count=3, interval_s=1, speed=10)
    assert len(sim.stations) == 3 and sim.scenario.interval_s == 1 and sim.speed == 10
    with pytest.raises(ValueError):
        Simulator("nope")


def test_restarted_simulator_is_not_taken_for_duplicates(engine, clock):
    """A second run (new process) must not be swallowed by the persisted dedupe keys of the first."""
    for run_start in (T0, T0 + 120):
        sim = Simulator("demo", seed=1)
        t = run_start
        for _ in range(40):
            t += 0.5
            clock.t = t
            engine.ingest_many(sim.step(t))
    st = engine.stations["M17:SIM-A01"]
    assert st.last_heard > T0 + 120
