# SPDX-License-Identifier: MIT
"""FP3.1 S6: lab store, service, routers and the event recorder (HOST, SYNTHETIC / SIMULATION). The routers are
mounted here the way docs/fp31/s6/requests/001 asks S4 to mount them."""
import sqlite3
import time

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from m17link.telemetry import labsynth
from m17link.telemetry import measure as M
from m17link_vgw.api.routers import lab as lab_routes, maps as map_routes
from m17link_vgw.events import EventBus
from m17link_vgw.lab import LabError, LabService, LabStore
from m17link_vgw.lab.recorder import Recorder

A = "/api/v1/lab"


def app_for(tmp_path, *, allow=None, recorder=False, clock=None):
    store = LabStore(tmp_path / "lab.sqlite3")
    kw = {"clock": clock} if clock else {}
    service = LabService(store, allow_location=allow, **kw)
    rec = Recorder(store, callsigns={"A": "N0SYN-A", "B": "N0SYN-B"}, category="SIMULATION",
                   gateway_position=(31.8969, 35.0095)) if recorder else None
    audit = []

    def viewer(request: Request):
        if request.headers.get("x-role") not in ("viewer", "admin"):
            raise HTTPException(401, "login")
        return {"role": request.headers["x-role"]}

    def admin(request: Request):
        if viewer(request)["role"] != "admin":
            raise HTTPException(403, "admin")
        return {"role": "admin"}

    app = FastAPI()
    app.include_router(lab_routes.create_router(service, viewer=viewer, admin=admin, recorder=rec,
                                                audit=lambda u, a, d: audit.append(a)))
    app.include_router(map_routes.create_router(lambda: [{"id": "m", "available": True, "bounds": [34, 29, 36, 34]}],
                                                viewer=viewer))
    c = TestClient(app, headers={"x-role": "admin"})
    c.service, c.recorder, c.audit = service, rec, audit
    return c


@pytest.fixture
def client(tmp_path):
    c = app_for(tmp_path)
    assert c.post(f"{A}/demo", json={"seed": 1, "policy": "fixed"}).status_code == 201
    return c


EXP = "synthetic-fixed-1"


def test_roles(tmp_path):
    c = app_for(tmp_path)
    assert c.get(f"{A}/experiments", headers={"x-role": ""}).status_code == 401
    viewer = {"x-role": "viewer"}
    assert c.get(f"{A}/experiments", headers=viewer).status_code == 200
    for method, path, body in (("post", "/demo", {}), ("post", "/experiments", {"name": "n"}),
                               ("post", "/experiments/x/records", {"records": []}),
                               ("post", "/experiments/x/markers", {"note": "n"}),
                               ("post", "/experiments/x/record", None), ("delete", "/experiments/x", None)):
        r = c.request(method, A + path, json=body, headers=viewer)
        assert r.status_code == 403, path
    assert c.audit == []


def test_demo_is_idempotent_and_views_answer(client):
    n = client.get(f"{A}/experiments").json()["experiments"][0]["records"]
    client.post(f"{A}/demo", json={"seed": 1})
    assert client.get(f"{A}/experiments").json()["experiments"][0]["records"] == n
    s = client.get(f"{A}/experiments/{EXP}/summary").json()
    assert s["categories"] == ["SYNTHETIC"] and s["links"]["a_to_b"]["frames"]["transmissions"] > 10
    assert s["links"]["a_to_b"]["frames"] != s["links"]["b_to_a"]["frames"]
    series = client.get(f"{A}/experiments/{EXP}/series", params={"metric": "snr"}).json()
    assert series["kinds"] == ["unavailable"] and all(p["mean"] is None for p in series["points"])
    ev = client.get(f"{A}/experiments/{EXP}/events").json()["events"]
    assert {"message", "marker", "recovery"} <= {e["type"] for e in ev}
    r = client.get(f"{A}/experiments/{EXP}/ranges").json()
    assert r["field_evidence"] is False and 1.0 in r["checkpoints_km"]


def test_map_places_values_at_the_mobile_radio(client):
    for link in ("a_to_b", "b_to_a"):
        m = client.get(f"{A}/experiments/{EXP}/map", params={"link": link}).json()
        assert m["mobile"] == "A" and m["coverage_inferred"] is False
        assert len({(p["lat"], p["lon"]) for p in m["points"]}) > 10        # along the route, not at the base
        # every value says how it was placed and how far off it can be; nothing beyond the limit is drawn
        assert all(p["class"] in ("observed", "interpolated", "estimated") for p in m["points"])
        assert all(0 < p["uncertainty_m"] <= m["policy"]["max_uncertainty_m"] for p in m["points"])
        assert m["policy"]["profile"] == "urban"
        assert sum(m["location"].values()) == len(m["points"]) + m["unplaced"] + m["filtered_out"]
        assert m["stations"]["A"]["stale"] and m["relative"]["stale"]       # synthetic time is long past
    assert m["unplaced"] >= 0 and m["markers"]


def test_map_fresh_stale_and_missing_gps(tmp_path):
    now = time.time()
    c = app_for(tmp_path, clock=lambda: now)
    exp = c.post(f"{A}/experiments", json={"name": "gps"}).json()["id"]

    def pos(i, p, utc):
        return M.Record(event_id=f"p{i}", experiment_id=exp, type="position", utc=utc, observer="A", link=M.A_TO_B,
                        source="t", position=p).to_dict()
    c.post(f"{A}/experiments/{exp}/records",
           json={"records": [pos(1, M.position(31.9, 35.0, at=now - 5, fix_time=now - 5), now - 5)]})
    assert c.get(f"{A}/experiments/{exp}/map").json()["stations"]["A"]["stale"] is False
    c.post(f"{A}/experiments/{exp}/records", json={"records": [pos(2, M.Position(M.GPS_MISSING), now - 1)]})
    st = c.get(f"{A}/experiments/{exp}/map").json()["stations"]["A"]
    assert st["stale"] is True and st["no_fix_since"] == pytest.approx(now - 1) and st["lat"] == 31.9


def test_import_reports_invalid_duplicate_conflict_and_order(client):
    exp = client.post(f"{A}/experiments", json={"name": "imp"}).json()["id"]

    def doc(eid, utc):
        return M.Record(event_id=eid, experiment_id=exp, type="sample", utc=utc, observer="B", source="t").to_dict()
    bad = doc("bad", 5.0) | {"observer": "Z"}
    other = doc("o", 5.0) | {"experiment_id": EXP}
    out = client.post(f"{A}/experiments/{exp}/records", json={"records": [
        doc("a", 100.0), doc("a", 100.0), doc("a", 101.0), doc("b", 50.0), bad, other]}).json()
    assert (out["added"], out["duplicate"], out["conflict"], out["out_of_order"], out["invalid"]) == (2, 1, 1, 1, 2)
    assert len(out["errors"]) == 2


def test_empty_experiment(client):
    exp = client.post(f"{A}/experiments", json={"name": "empty"}).json()["id"]
    assert client.get(f"{A}/experiments/{exp}/summary").json()["links"]["a_to_b"]["frames"] is None
    m = client.get(f"{A}/experiments/{exp}/map").json()
    assert m["stations"] == {} and m["points"] == [] and m["relative"] is None
    assert client.get(f"{A}/experiments/{exp}/series", params={"metric": "rssi"}).json()["points"] == []
    assert client.get(f"{A}/experiments/{exp}/export").status_code == 200
    assert client.get(f"{A}/experiments/nope/summary").status_code == 404
    assert client.get(f"{A}/experiments/{exp}/series", params={"metric": "x"}).status_code == 422


def test_export_privacy(tmp_path):
    c = app_for(tmp_path, allow=lambda call: call != "N0SYN-A")
    c.post(f"{A}/demo", json={})
    url = f"{A}/experiments/{EXP}/export"
    plain = c.get(url).text
    assert "31.8969" not in plain
    p = c.get(url + "/preview", params={"include_positions": True}).json()
    assert p["coordinates_withheld"] > 0
    body = c.get(url, params={"include_positions": True}).text
    rows = [ln.split(",") for ln in body.splitlines()[2:]]
    assert any("31.8969000" in r for r in rows) and not any("N0SYN-A" in r and "31.8969000" in r for r in rows)
    assert c.get(url, params={"fmt": "gpx"}).status_code == 422             # coordinates not chosen
    gpx = c.get(url, params={"fmt": "gpx", "include_positions": True})
    assert "N0SYN-A" not in gpx.text and gpx.headers["content-disposition"].endswith('.gpx"')
    m = c.get(f"{A}/experiments/{EXP}/map").json()
    assert "A" not in m["stations"] and m["routes"]["A"] == [] and m["withheld_by_privacy"] > 0


def test_no_read_route_shows_a_hidden_coordinate(tmp_path):
    """C13 regression: with sharing refused for every station, no read route answers with one of their coordinates."""
    (tmp_path / "open").mkdir()
    (tmp_path / "hidden").mkdir()
    seen = app_for(tmp_path / "open")
    hidden = app_for(tmp_path / "hidden", allow=lambda _call: False)
    for c in (seen, hidden):
        c.post(f"{A}/demo", json={})
    rs = labsynth.experiment(1, experiment_id=EXP)
    secrets = {f"{v:.4f}" for r in rs if r.position and r.position.lat is not None and r.callsign
               for v in (r.position.lat, r.position.lon)}
    assert len(secrets) > 20
    views = ["summary", "series?metric=rssi", "events?limit=5000", "map", "reconcile?limit=5000", "report",
             "report.html", "replay?limit=2000", "ranges", "export?include_positions=true",
             "export/preview?include_positions=true"]
    leaking = []
    for view in views:
        r = hidden.get(f"{A}/experiments/{EXP}/{view}")
        assert r.status_code == 200, (view, r.text[:200])
        if any(x in r.text for x in secrets):
            leaking.append(view)
    assert leaking == []
    assert any(x in seen.get(f"{A}/experiments/{EXP}/map").text for x in secrets)     # the search does find them


def test_replay_pages_cover_everything_once(client):
    seen, after = [], None
    while True:
        params = {"limit": 17} | ({} if after is None else {"after": after})
        page = client.get(f"{A}/experiments/{EXP}/replay", params=params).json()
        seen += [r["event_id"] for r in page["records"]]
        after = page["next_after"]
        if page["done"]:
            break
    total = client.get(f"{A}/experiments").json()["experiments"][0]["records"]
    assert len(seen) == len(set(seen)) == total


def test_offline_map_status(client):
    r = client.get("/api/v1/maps/offline", params={"lat": 31.9, "lon": 35.0}).json()
    assert r["any_available"] and r["packages"][0]["covers_point"] is True
    assert r["packages"][0]["terms_known"] is False
    assert map_routes.covers(None, 31.9, 35.0) is None


def test_large_history_is_bounded_and_quick(tmp_path):
    c = app_for(tmp_path)
    exp = c.service.create({"name": "big"})["id"]
    recs = [M.Record(event_id=str(i), experiment_id=exp, type="sample", utc=1_700_000_000.0 + i, observer="A",
                     link=M.A_TO_B, source="t", position=M.position(31.0 + i * 1e-6, 35.0, at=1_700_000_000.0 + i),
                     metrics=(M.metric("rssi", -90.0, source="t", kind=M.ESTIMATED),)) for i in range(30_000)]
    t0 = time.time()
    assert c.service.store.add(recs)["added"] == 30_000
    s = c.get(f"{A}/experiments/{exp}/series", params={"metric": "rssi", "buckets": 200}).json()
    m = c.get(f"{A}/experiments/{exp}/map", params={"metric": "rssi"}).json()
    assert s["samples"] == 30_000 and len(s["points"]) <= 200
    assert len(m["points"]) <= 4001 and len(m["routes"]["A"]) <= 4001
    assert time.time() - t0 < 60                                        # a guard against quadratic work, not a benchmark
    c.service.store.max_records = 30_000
    extra = M.Record(event_id="x", experiment_id=exp, type="sample", utc=1.0, observer="A", source="t")
    assert c.service.store.add([extra])["refused_full"] == 1


def test_checkpoint_marker_declares_what_was_sent(client):
    exp = client.post(f"{A}/experiments", json={"name": "cp"}).json()["id"]
    client.post(f"{A}/experiments/{exp}/markers", json={"note": "checkpoint 3 km voice=10 position=5"})
    doc = M.Record(event_id="p1", experiment_id=exp, type="position", utc=time.time() + 1, observer="A",
                   link=M.A_TO_B, source="t", position=M.position(31.9, 35.0, at=time.time()))
    client.post(f"{A}/experiments/{exp}/records", json={"records": [doc.to_dict()]})
    point = client.get(f"{A}/experiments/{exp}/ranges").json()["metrics"]["position"]["points"][0]
    assert point["km"] == 3.0 and point["stat"]["n"] == 5


def test_newer_database_is_refused(tmp_path):
    db = sqlite3.connect(tmp_path / "lab.sqlite3")
    db.execute("PRAGMA user_version=9")
    db.close()
    with pytest.raises(LabError):
        LabStore(tmp_path / "lab.sqlite3")


def test_recorder_listens_to_the_event_bus(tmp_path):
    c = app_for(tmp_path, recorder=True)
    exp = c.post(f"{A}/experiments", json={"name": "live"}).json()["id"]
    bus = EventBus()
    bus.listen(c.recorder.on_event)
    now = time.time()
    bus.publish("radio.rx", {"src": "N0SYN-A", "signal": {}, "at": now})          # not recording yet
    assert c.post(f"{A}/experiments/{exp}/record").json()["recording"] == exp
    bus.publish("radio.rx", {"src": "N0SYN-A", "signal": {"rssi_dbm": -101.0}, "at": now})
    bus.publish("radio.rx", {"src": "OTHER", "signal": {}, "at": now})
    bus.publish("position.new", {"station_id": "N0SYN-A", "position": {"lat": 31.9, "lon": 35.01, "fix_time": now,
                                                                      "rx_time": now, "source": "m17"}})
    bus.publish("position.new", {"station_id": "N0SYN-A", "no_fix": True, "rx_time": now + 1})
    message = {"id": "m1", "direction": "out", "station_id": "N0SYN-A"}
    for state in ("QUEUED", "TRANSMITTED", "ACKNOWLEDGED"):
        bus.publish("message.state", {"id": "m1", "state": state, "message": message})
    bus.publish("message.state", {"released": 3})                                  # another shape: ignored
    bus.publish("radio.rx", {"src": "N0SYN-A", "signal": {"rssi_dbm": 9999}, "at": now})     # refused, never raises
    assert c.post(f"{A}/experiments/{exp}/record", params={"on": False}).json()["recording"] is None
    rs = list(c.service.store.records(exp))
    assert sorted(r.type for r in rs) == ["message"] * 3 + ["position"] * 2 + ["sample"]
    sample = next(r for r in rs if r.type == "sample")
    assert sample.get("rssi").kind == M.ESTIMATED and sample.get("snr").value is None
    assert sample.get("frame_loss").kind == M.UNAVAILABLE and sample.position.validity == M.GPS_UNKNOWN_AGE
    ack = next(r for r in rs if r.delivery and r.delivery.state == "ACKNOWLEDGED")
    assert ack.delivery.latency_s is not None and ack.link == M.B_TO_A
    assert c.recorder.counters["errors"] == 1
    assert c.audit == ["lab.create", "lab.record", "lab.stop"]
