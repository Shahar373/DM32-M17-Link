# SPDX-License-Identifier: MIT
from .conftest import T0, ev


def test_untrusted_source_rejected(engine):
    r = engine.ingest(ev(source="unknown-bridge"))
    assert r.outcome == "untrusted_source" and not engine.stations


def test_simulator_source_requires_simulation_flag(engine):
    assert engine.ingest(ev(source="simulator", simulation=False)).outcome == "untrusted_source"
    assert engine.ingest(ev(source="simulator", simulation=True)).outcome == "position"


def test_simulator_refused_when_simulation_disabled(engine):
    engine.allow_simulation = False
    assert engine.ingest(ev(source="simulator", simulation=True)).outcome == "untrusted_source"


def test_position_without_consent_is_discarded(engine):
    r = engine.ingest(ev(consent_state="unknown"))
    assert r.outcome == "heard" and "position_without_consent_discarded" in r.warnings
    st = engine.stations["M17:SIM-A01"]
    assert st.position is None and st.last_heard is not None


def test_withdrawn_consent_removes_position_and_history(engine, clock):
    engine.ingest(ev())
    clock.t = T0 + 5
    engine.ingest(ev(lat=30.62, t=T0 + 5))
    assert len(engine.store.history("M17:SIM-A01")) == 2
    r = engine.ingest(ev(lat=None, lon=None, fix_valid=None, consent_state="withdrawn", t=T0 + 6))
    assert r.outcome == "withdrawn"
    v = engine.view(engine.stations["M17:SIM-A01"])
    assert v["status"] == "sharing_disabled" and v["position"] is None
    assert engine.store.history("M17:SIM-A01") == []


def test_real_history_off_by_default(tmp_path, clock):
    from m17link_station_map import config as cfgmod
    from m17link_station_map.engine import Engine
    from m17link_station_map.store import Store
    c = cfgmod.Config(data_dir=str(tmp_path))
    assert c.history.real_enabled is False
    s = Store(c.db_path)
    e = Engine(c, s, clock=clock)
    e.ingest(ev(simulation=False))
    assert e.stations["M17:SIM-A01"].position is not None
    assert s.history() == []
    e.ingest(ev(callsign="SIM-B02", simulation=True))
    assert len(s.history()) == 1
    s.close()


def test_delete_history_one_and_all(engine, clock):
    engine.ingest(ev(callsign="SIM-A01"))
    engine.ingest(ev(callsign="SIM-B02"))
    assert engine.delete_history("M17:SIM-A01") == 1
    assert [h["station_id"] for h in engine.store.history()] == ["M17:SIM-B02"]
    assert engine.delete_history() == 1
    assert engine.store.history() == []


def test_retention_prunes_old_history(engine, clock):
    engine.config.history.retention_hours = 1
    engine.ingest(ev(t=T0))
    clock.t = T0 + 3 * 3600
    engine.ingest(ev(lat=30.7, t=T0 + 3 * 3600))
    out = engine.maintenance()
    assert out["history_pruned"] == 1
    assert [h["lat"] for h in engine.store.history()] == [30.7]


def test_simulated_reports_cannot_take_over_a_real_station(engine):
    engine.allow_simulation = True
    assert engine.ingest(ev(callsign="SIM-A01", simulation=False)).outcome == "position"
    r = engine.ingest(ev(callsign="SIM-A01", source="simulator", simulation=True, lat=31.0, t=T0 + 5))
    assert r.outcome == "rejected" and r.errors[0][0] == "simulation_mismatch"
    st = engine.stations["M17:SIM-A01"]
    assert st.simulation is False and st.position.latitude != 31.0
    engine.clear_simulation()
    assert "M17:SIM-A01" in engine.stations  # "clear simulation" never removes a real station


def test_real_reports_cannot_land_on_a_simulated_station(engine):
    engine.allow_simulation = True
    engine.ingest(ev(callsign="SIM-B02", source="simulator", simulation=True))
    r = engine.ingest(ev(callsign="SIM-B02", t=T0 + 5, simulation=False))
    assert r.outcome == "rejected" and engine.stations["M17:SIM-B02"].simulation is True
    engine.ingest(ev(callsign="SIM-C03", t=T0 + 6, simulation=False))
    assert engine.merge_station("M17:SIM-B02", "M17:SIM-C03") is False
