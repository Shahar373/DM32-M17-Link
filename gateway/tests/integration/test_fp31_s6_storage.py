# SPDX-License-Identifier: MIT
"""FP3.1 S6: recording limits, retention, the recorder on a full or broken store, IMBE voice events and the mounted
routers' new views (HOST, SYNTHETIC)."""
from types import SimpleNamespace

import pytest
from test_fp31_s6_lab_api import EXP, A, app_for

from m17link.telemetry import measure as M
from m17link_vgw.lab import LabStore
from m17link_vgw.lab.recorder import Recorder


def sample(exp, i):
    return M.Record(event_id=f"s{i}", experiment_id=exp, type="sample", utc=100.0 + i, observer="B", source="t")


def test_limits_refuse_and_never_delete(tmp_path):
    free = [10**12]
    st = LabStore(tmp_path / "a.sqlite3", max_records=3, min_free_bytes=1000, free_bytes=lambda: free[0])
    st.create("x", 0, {})
    assert st.add([sample("x", i) for i in range(5)])["refused_full"] == 2 and st.count("x") == 3
    free[0] = 10
    assert st.storage()["full"] == "disk_low" and st.add([sample("x", 9)])["refused_full"] == 1
    free[0] = 10**12
    st.max_bytes = 1
    assert st.storage()["full"] == "database_limit" and st.count("x") == 3


def test_retention_is_a_dry_run_until_asked_and_keeps_open_experiments(tmp_path):
    st = LabStore(tmp_path / "a.sqlite3", min_free_bytes=0)
    for e in ("old", "open", "new"):
        st.create(e, 0, {})
        st.add([sample(e, 1)])
    st.end("old", 10)
    st.end("new", 1000)
    assert st.purge(500) == {"experiments": ["old"], "records": 1, "applied": False} and st.count("old") == 1
    st.purge(500, apply=True)
    assert [e["id"] for e in st.list()].count("old") == 0 and st.count("open") == st.count("new") == 1


def event(type_, data, seq=1):
    return SimpleNamespace(type=type_, data=data, seq=seq, ts=200.0)


def test_recorder_stops_on_a_full_store_and_on_repeated_errors(tmp_path):
    st = LabStore(tmp_path / "a.sqlite3", max_records=1, min_free_bytes=0)
    st.create("x", 0, {})
    rec = Recorder(st)
    rec.start("x")
    for i in range(3):
        rec.on_event(event("radio.rx", {"src": "N0AAA", "signal": {}, "at": 100.0 + i}, i))
    rec.flush()
    assert rec.experiment is None and rec.stopped_reason == "storage_full" and st.count("x") == 1
    rec.start("x")
    st.close()                                       # the database goes away under it
    for i in range(10):
        rec.on_event(event("radio.rx", {"src": "N0AAA", "signal": {}, "at": 1.0}, i))
    rec.flush()
    assert rec.experiment is None and rec.stopped_reason == "errors" and rec.counters["errors"] == 5


def test_received_imbe_call_is_recorded_with_the_receivers_own_counts(tmp_path):
    st = LabStore(tmp_path / "a.sqlite3", min_free_bytes=0)
    st.create("x", 0, {})
    rec = Recorder(st, callsigns={"A": "N0SYN-A"}, category="SIMULATION")
    rec.start("x")
    stats = {"rx_valid": True, "rx": {"frames_span": 100, "frames_ok": 90, "tail_unknown": False}}
    call = {"direction": "in", "station_id": "N0SYN-A", "codec": "imbe_4400", "created_at": 150.0,
            "evidence": {"engine": {"stats": stats}}}
    rec.on_event(event("voice.new", call, 1))
    rec.on_event(event("voice.new", call | {"direction": "out"}, 2))
    rec.on_event(event("voice.new", call | {"evidence": {"engine": {"stats": stats | {"rx_valid": False}}}}, 3))
    rec.flush()
    good, refused = st.records("x")
    assert (good.codec, good.mode_effective, good.value("frame_loss")) == ("imbe_4400", "hd_live", 0.1)
    assert good.value("frames_expected") == 100 and good.link == M.A_TO_B
    assert refused.value("frame_loss") is None


@pytest.fixture
def client(tmp_path):
    c = app_for(tmp_path)
    c.service.store.min_free_bytes = 0
    c.post(f"{A}/demo", json={"seed": 1})
    return c


def test_report_reconcile_sheet_research_storage(client):
    rep = client.get(f"{A}/experiments/{EXP}/report").json()
    assert rep["codecs"] == ["imbe_4400"] and set(rep["limits"]) == {"voice", "text", "position", "recovery"}
    assert sum(rep["location"].values()) > 0 and any("סינתטי" in w for w in rep["warnings"])
    page = client.get(f"{A}/experiments/{EXP}/report.html")
    assert page.headers["content-disposition"].startswith("attachment") and "<script" not in page.text
    rc = client.get(f"{A}/experiments/{EXP}/reconcile", params={"limit": 10}).json()
    assert len(rc["transmissions"]) == 10 and rc["total"] > 100
    exp = client.post(f"{A}/experiments", json={"name": "field", "speed_profile": "walking"}).json()["id"]
    sheet = "utc,direction,traffic,event,seq,mode\n2027-01-01T10:00:00Z,a_to_b,voice,sent,1,imbe\n"
    out = client.post(f"{A}/experiments/{exp}/sheet", json={"csv": sheet}).json()
    assert (out["added"], out["errors"]) == (1, [])
    assert client.post(f"{A}/experiments/{exp}/sheet", json={"csv": sheet}).json()["duplicate"] == 1
    assert client.post(f"{A}/experiments/{exp}/sheet", json={"csv": sheet},
                       headers={"x-role": "viewer"}).status_code == 403
    assert client.get(f"{A}/research").json()["available"] is False
    assert client.get(f"{A}/storage").json()["full"] is None
    assert client.post(f"{A}/retention", json={"older_than_days": 30}).json()["applied"] is False
    bad = client.get(f"{A}/experiments/{EXP}/map", params={"confidence": "unlocated"})
    assert bad.status_code == 422
    only = client.get(f"{A}/experiments/{EXP}/map", params={"confidence": "observed"}).json()
    assert {p["class"] for p in only["points"]} <= {"observed"} and only["filtered_out"] > 0
    tight = client.get(f"{A}/experiments/{EXP}/map", params={"max_uncertainty_m": 1}).json()
    assert tight["points"] == [] and tight["unplaced"] > 0


def test_build_as_the_loader_calls_it(tmp_path):
    """``build(ctx)`` with the fields S4's FeatureContext documents (the loader itself lives on S4's branch)."""
    import asyncio

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from m17link_vgw.api.routers import lab as lab_routes
    from m17link_vgw.api.routers import maps as map_routes
    from m17link_vgw.events import EventBus

    gw = SimpleNamespace(bus=EventBus(), backend=SimpleNamespace(physical=False),
                         stations=SimpleNamespace(get=lambda _c: {"allow_location": False}),
                         gwpos=SimpleNamespace(current=lambda: SimpleNamespace(valid=False, source="none")))
    cfg = SimpleNamespace(gateway=SimpleNamespace(data_dir=str(tmp_path), callsign="N0SYN-B"))
    who = lambda: {"name": "t", "role": "admin"}
    ctx = SimpleNamespace(gw=gw, cfg=cfg, viewer=who, admin=who, audit=lambda *a: None)
    app = FastAPI()
    app.include_router(lab_routes.build(ctx))
    app.include_router(map_routes.build(ctx))
    asyncio.run(lab_routes.startup(ctx))
    with TestClient(app) as c:
        exp = c.post(f"{A}/experiments", json={"name": "b"}).json()["id"]
        assert c.post(f"{A}/experiments/{exp}/record").status_code == 200
        gw.bus.publish("radio.rx", {"src": "4X1ABC", "signal": {}, "at": 100.0})
        assert lab_routes._live[id(ctx)][1].flush()
        assert c.get(f"{A}/experiments/{exp}/summary").json()["categories"] == ["SIMULATION"]
        assert c.get("/api/v1/maps/offline").json()["any_available"] is True
        assert c.get("/api/v1/maps/offline/demo-natural-earth/check").json()["tiles"] > 0
        assert c.get("/api/v1/maps/offline/nope/check").status_code == 404
    asyncio.run(lab_routes.shutdown(ctx))
    assert (tmp_path / "lab.sqlite3").is_file()
