# SPDX-License-Identifier: MIT
"""Phase 16.2 K18: bounded station records. Archiving is non-destructive; deletion only by policy; favorites are
never touched; an archived station comes back by itself; the v2 -> v3 database migration archives nothing."""
import json
import sqlite3

import pytest

from m17link_station_map import config as cfgmod
from m17link_station_map.engine import Engine
from m17link_station_map.store import DB_SCHEMA_VERSION, Store

from .conftest import T0, ev

DAY = 86400.0


def _real(callsign, t, **kw):
    return ev(callsign=callsign, t=t, simulation=False, **kw)


def test_inactive_real_station_is_archived_not_deleted(engine, clock):
    engine.config.history.real_enabled = True
    engine.config.history.retention_hours = 24 * 365       # the history policy is separate (and kept)
    engine.ingest(_real("OLD1", T0))
    engine.ingest(_real("NEW1", T0))
    clock.t = T0 + 31 * DAY
    engine.ingest(_real("NEW1", clock.t))
    out = engine.maintenance()
    assert out["archived"] == 1 and out["deleted"] == 0
    assert "M17:OLD1" not in engine.stations and "M17:NEW1" in engine.stations
    assert "M17:OLD1" in engine.removed                # the page is told the marker went away (next delta)
    rows, total = engine.store.archived()
    assert total == 1 and rows[0].station_id == "M17:OLD1"
    assert [h["station_id"] for h in engine.store.history("M17:OLD1")] == ["M17:OLD1"]   # its track is kept


def test_archived_station_returns_when_heard_again(engine, clock):
    engine.ingest(_real("OLD1", T0, battery_percent=50))
    clock.t = T0 + 40 * DAY
    engine.maintenance()
    assert "M17:OLD1" not in engine.stations
    r = engine.ingest(_real("OLD1", clock.t, lat=30.9))
    assert r.outcome == "position"
    st = engine.stations["M17:OLD1"]
    assert st.counters["reports"] == 2 and st.first_heard == T0     # the same record, not a new one
    assert engine.store.archived()[1] == 0
    assert engine.retention_counters["revived"] == 1


def test_favorites_are_never_archived_or_deleted(engine, clock):
    engine.config.retention.delete_inactive_days = 60
    engine.ingest(_real("FAV1", T0))
    engine.ingest(ev(callsign="SIMFAV", t=T0))          # simulated favorite
    engine.set_favorite("M17:FAV1", True)
    engine.set_favorite("M17:SIMFAV", True)
    clock.t = T0 + 400 * DAY
    engine.maintenance()
    assert {"M17:FAV1", "M17:SIMFAV"} <= set(engine.stations)


def test_real_stations_are_deleted_only_with_an_operator_policy(engine, clock):
    engine.ingest(_real("OLD1", T0))
    clock.t = T0 + 1000 * DAY
    engine.maintenance()
    assert engine.store.archived()[1] == 1                       # default: archived, never deleted
    engine.config.retention.delete_inactive_days = 365           # the operator sets a policy
    out = engine.maintenance()
    assert out["deleted"] == 1 and engine.store.archived()[1] == 0
    assert engine.store.history("M17:OLD1") == []
    assert engine.retention_counters["deleted_real"] == 1


def test_simulated_stations_are_deleted_after_a_day(engine, clock):
    engine.ingest(ev(callsign="SIM1", t=T0))
    engine.ingest(_real("REAL1", T0))
    clock.t = T0 + 25 * 3600
    out = engine.maintenance()
    assert out["deleted"] == 1 and "M17:SIM1" not in engine.stations and "M17:REAL1" in engine.stations
    assert engine.retention_counters["deleted_simulated"] == 1


def test_archive_disabled_keeps_everything_in_memory(engine, clock):
    engine.config.retention.archive_inactive_days = 0
    engine.ingest(_real("OLD1", T0))
    clock.t = T0 + 5000 * DAY
    assert engine.maintenance()["archived"] == 0 and "M17:OLD1" in engine.stations


def test_restore_action_and_delete_of_an_archived_station(engine, clock):
    engine.ingest(_real("OLD1", T0))
    engine.ingest(_real("OLD2", T0))
    clock.t = T0 + 31 * DAY
    engine.maintenance()
    assert engine.restore_archived("M17:OLD1") and "M17:OLD1" in engine.stations
    engine.maintenance()                                       # not archived again at once after a restore
    assert "M17:OLD1" in engine.stations
    assert engine.delete_station("M17:OLD2")                   # an operator delete also reaches the archive
    assert engine.store.archived()[1] == 0
    assert not engine.restore_archived("M17:NOPE")


def test_restart_loads_only_active_stations(cfg, clock):
    store = Store(cfg.db_path)
    e = Engine(cfg, store, clock=clock)
    e.ingest(_real("OLD1", T0))
    e.ingest(_real("NEW1", T0))
    clock.t = T0 + 31 * DAY
    e.ingest(_real("NEW1", clock.t))
    e.maintenance()
    store.close()
    store = Store(cfg.db_path)
    e2 = Engine(cfg, store, clock=clock)
    assert set(e2.stations) == {"M17:NEW1"}
    assert e2.ingest(_real("OLD1", clock.t + 1)).outcome == "position" and "M17:OLD1" in e2.stations
    store.close()


def test_v2_database_migrates_without_archiving_or_deleting(tmp_path, clock):
    path = tmp_path / "station_map.sqlite3"
    con = sqlite3.connect(path)               # a Phase 16 (schema v2) database
    con.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta VALUES ('schema_version', '2');
        CREATE TABLE stations (station_id TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL);
    """)
    for i in range(3):
        con.execute("INSERT INTO stations VALUES (?, ?, ?)",
                    (f"M17:OLD{i}", json.dumps({"station_id": f"M17:OLD{i}", "last_heard": T0 - 400 * DAY,
                                                "simulation": False}), T0))
    con.commit()
    con.close()
    store = Store(path)
    assert store.migrated_from == 2
    assert store.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == \
        str(DB_SCHEMA_VERSION) == "3"
    cfg = cfgmod.Config(data_dir=str(tmp_path))
    e = Engine(cfg, store, clock=clock)
    assert len(e.stations) == 3                # the upgrade itself archives nothing
    e.maintenance()                            # the first maintenance archives (does not delete) them
    assert len(e.stations) == 0 and store.archived()[1] == 3
    store.close()


def test_retention_configuration_is_checked(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"retention": {"archive_inactive_days": 30, "delete_inactive_days": 10}}))
    with pytest.raises(ValueError, match="shorter"):
        cfgmod.load(p)
    p.write_text(json.dumps({"retention": {"archive_inactive_days": -1}}))
    with pytest.raises(ValueError):
        cfgmod.load(p)
    p.write_text(json.dumps({"retention": {"archive_inactive_days": 7, "delete_inactive_days": 0}}))
    assert cfgmod.load(p).retention.archive_inactive_days == 7


def test_source_table_is_bounded(engine):
    engine.config.allowed_sources = ["file-replay"]
    engine.config.retention.max_sources = 16
    for i in range(100):
        engine.ingest(ev(callsign="X1", source=f"made-up-{i}"))      # untrusted: refused, but recorded
    assert len(engine.sources) <= 16 and engine.counters["sources_dropped"] >= 84


def test_api_archive_listing_detail_and_restore(cfg, clock, tmp_path):
    from fastapi.testclient import TestClient

    from m17link_station_map.server import create_app
    app = create_app(cfg)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        e = app.state.engine
        e.clock = clock
        e.ingest(_real("OLD1", T0))
        clock.t = T0 + 31 * DAY
        e.maintenance()
        r = c.get("/api/v1/stations-archive").json()
        assert r["total"] == 1 and r["stations"][0]["archived"] is True
        assert r["policy"]["delete_inactive_days"] == 0
        assert c.get("/api/v1/stations/M17:OLD1").json()["archived"] is True
        assert c.post("/api/v1/stations/M17:OLD1/restore").status_code == 403       # page token required
        ui = app.state.ui_token
        assert c.post("/api/v1/stations/M17:OLD1/restore", headers={"x-m17map-ui": ui}).status_code == 200
        assert "M17:OLD1" in [s["station_id"] for s in c.get("/api/v1/stations").json()["stations"]]
        assert c.get("/api/v1/info").json()["station_retention"]["archive_inactive_days"] == 30
