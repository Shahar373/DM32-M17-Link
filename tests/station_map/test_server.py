# SPDX-License-Identifier: MIT
import json
import time

import pytest
from .conftest import T0, ev
from fastapi.testclient import TestClient

from m17link_station_map import config as cfgmod
from m17link_station_map.server import create_app
from m17link_station_map.timeutil import iso, now


@pytest.fixture
def client(tmp_path):
    c = cfgmod.Config(data_dir=str(tmp_path))
    c.history.real_enabled = True
    app = create_app(c)
    with TestClient(app, base_url="http://127.0.0.1:8417") as tc:
        tc.ui = app.state.ui_token
        tc.token = app.state.ingest_token
        tc.app = app
        yield tc


def live_ev(**kw):
    t = now()
    d = ev(t=t, **kw)
    return d


def auth(c):
    return {"Authorization": f"Bearer {c.token}"}


def ui(c):
    return {"X-M17Map-UI": c.ui}


def test_page_and_static(client):
    r = client.get("/")
    assert r.status_code == 200 and client.ui in r.text and "Content-Security-Policy" in r.headers
    for p in ["/static/app.js", "/static/vendor/leaflet/leaflet.js", "/static/styles.css", "/api/v1/schema"]:
        assert client.get(p).status_code == 200, p


def test_ingest_requires_token(client):
    assert client.post("/api/v1/events", content=json.dumps(live_ev())).status_code == 401
    r = client.post("/api/v1/events", content=json.dumps([live_ev()]), headers=auth(client))
    assert r.status_code == 200 and r.json()["results"][0]["outcome"] == "position"
    st = client.get("/api/v1/stations").json()
    assert len(st["stations"]) == 1 and st["stations"][0]["status"] == "current"


def test_ingest_jsonl_and_invalid(client):
    body = "\n".join([json.dumps(live_ev()), "{bad json", json.dumps(live_ev(lat=95))])
    r = client.post("/api/v1/events", content=body, headers=auth(client)).json()["results"]
    assert [x["outcome"] for x in r] == ["position", "rejected", "rejected"]
    assert r[2]["errors"][0]["code"] == "latitude_out_of_range"
    assert client.post("/api/v1/events", content=b"x" * (1024 * 1024 + 1), headers=auth(client)).status_code == 413


def test_ui_actions_need_ui_token(client):
    for method, path in [("post", "/api/v1/sim"), ("delete", "/api/v1/history?confirm=true"),
                         ("post", "/api/v1/settings"), ("post", "/api/v1/sharing"), ("post", "/api/v1/maps/rescan")]:
        assert getattr(client, method)(path).status_code == 403, path
    assert client.get("/api/v1/export?confirm=true").status_code == 403


def test_dns_rebinding_host_refused(client):
    assert client.get("/api/v1/health", headers={"Host": "evil.example:8417"}).status_code == 421
    assert client.get("/api/v1/health", headers={"Host": "localhost:8417"}).status_code == 200


def test_export_needs_confirmation(client):
    client.post("/api/v1/events", content=json.dumps([live_ev()]), headers=auth(client))
    assert client.get("/api/v1/export?format=gpx", headers=ui(client)).status_code == 400
    r = client.get("/api/v1/export?format=gpx&confirm=true", headers=ui(client))
    assert r.status_code == 200 and "<gpx" in r.text and "attachment" in r.headers["content-disposition"]
    assert client.get(f"/api/v1/export?format=csv&confirm=true&ui={client.ui}").status_code == 200


def test_history_delete_and_simplify(client):
    t = now() - 50
    evs = [ev(lat=30.6 + i * 1e-5, lon=34.8, t=t + i) for i in range(20)]
    client.post("/api/v1/events", content=json.dumps(evs), headers=auth(client))
    h = client.get("/api/v1/history").json()["points"]
    assert len(h) == 20
    hs = client.get("/api/v1/history?simplify_m=5").json()["points"]
    assert len(hs) == 2
    assert client.delete("/api/v1/history", headers=ui(client)).status_code == 400
    assert client.delete("/api/v1/history?confirm=true", headers=ui(client)).json()["deleted"] == 20


def test_sharing_off_and_confirmation(client):
    assert client.get("/api/v1/sharing").json()["enabled"] is False
    assert client.post("/api/v1/sharing", json={"enabled": True}, headers=ui(client)).status_code == 400
    r = client.post("/api/v1/sharing", json={"enabled": True, "confirm": "share my location"}, headers=ui(client))
    assert r.json()["enabled"] is True and r.json()["transmit_implemented"] is False


def test_sharing_off_after_restart(tmp_path):
    c = cfgmod.Config(data_dir=str(tmp_path))
    for _ in range(2):
        app = create_app(c)
        with TestClient(app, base_url="http://127.0.0.1") as tc:
            assert tc.get("/api/v1/sharing").json()["enabled"] is False
            tc.post("/api/v1/sharing", json={"enabled": True, "confirm": "share my location"},
                    headers={"X-M17Map-UI": app.state.ui_token})


def test_settings_validate_and_apply(client):
    r = client.post("/api/v1/settings", json={"thresholds": {"current_s": 10, "recent_s": 5, "stale_s": 60}},
                    headers=ui(client))
    assert r.status_code == 400
    r = client.post("/api/v1/settings", json={"thresholds": {"current_s": 10, "recent_s": 60, "stale_s": 300},
                                              "history": {"real_enabled": False}}, headers=ui(client))
    assert r.status_code == 200 and r.json()["thresholds"]["current_s"] == 10
    assert client.app.state.cfg.history.real_enabled is False


def test_tiles_and_maps(client):
    m = client.get("/api/v1/maps").json()
    assert m["default"] == "demo-natural-earth"
    r = client.get("/tiles/demo-natural-earth/0/0/0.png")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert client.get("/tiles/demo-natural-earth/14/0/0.png").status_code == 404
    assert client.get("/tiles/nope/0/0/0.png").status_code == 404


def test_map_import_upload(client, tmp_path):
    from m17link_station_map import synthetic_tiles
    p = tmp_path / "syn.mbtiles"
    synthetic_tiles.build(p, maxzoom=1)
    r = client.post("/api/v1/maps/import?filename=My%20Area.mbtiles", content=p.read_bytes(), headers=ui(client))
    assert r.status_code == 200 and r.json()["imported"]["id"] == "my-area"
    assert any(x["id"] == "my-area" for x in client.get("/api/v1/maps").json()["maps"])
    r = client.post("/api/v1/maps/import?filename=bad.mbtiles", content=b"junk", headers=ui(client))
    assert r.status_code == 400


def test_data_import(client):
    body = "\n".join(json.dumps(live_ev(source="anything", callsign=f"SIM-{i:03d}")) for i in range(3)) + "\n{bad"
    r = client.post("/api/v1/import?filename=a.jsonl", content=body, headers=ui(client)).json()
    assert r["events"] == 3 and r["outcomes"] == {"position": 3} and len(r["parse_errors"]) == 1


def test_live_websocket_snapshot_and_delta(client):
    with client.websocket_connect("/api/v1/live", headers={"origin": "http://127.0.0.1:8417"}) as ws:
        snap = json.loads(ws.receive_text())
        assert snap["type"] == "snapshot" and snap["stations"] == []
        client.post("/api/v1/events", content=json.dumps([live_ev()]), headers=auth(client))
        for _ in range(20):
            m = json.loads(ws.receive_text())
            if m["type"] == "delta" and m["stations"]:
                assert m["stations"][0]["station_id"] == "M17:SIM-A01"
                break
        else:
            pytest.fail("no delta")


def test_live_websocket_foreign_origin_refused(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/live", headers={"origin": "http://evil.example"}) as ws:
            ws.receive_text()


def test_ingest_websocket(client):
    with client.websocket_connect("/api/v1/ingest", headers=auth(client)) as ws:
        ws.send_text(json.dumps([live_ev(), live_ev(callsign="SIM-B02")]))
        r = ws.receive_json()
        assert r["accepted"] == 2 and r["outcomes"] == {"position": 2}


def test_simulation_control(client):
    r = client.post("/api/v1/sim", json={"action": "start", "scenario": "ten", "interval_s": 0.5, "speed": 5},
                    headers=ui(client))
    assert r.json()["state"] == "running"
    time.sleep(1.5)
    st = client.get("/api/v1/stations").json()
    assert len(st["stations"]) == 10 and all(s["simulation"] for s in st["stations"])
    client.post("/api/v1/sim", json={"action": "pause"}, headers=ui(client))
    assert client.get("/api/v1/sim").json()["state"] == "paused"
    client.post("/api/v1/sim", json={"action": "stop"}, headers=ui(client))
    time.sleep(0.3)
    assert client.get("/api/v1/stations").json()["stations"] == []
    assert client.post("/api/v1/sim", json={"action": "start", "scenario": "x"}, headers=ui(client)).status_code == 400


def test_diagnostics_redacted(client):
    client.post("/api/v1/events", content=json.dumps([live_ev(message={"text": "secret words"})]),
                headers=auth(client))
    d = json.dumps(client.get("/api/v1/diagnostics").json())
    assert "SIM-A01" not in d and "30.61" not in d and "secret" not in d and client.token not in d


def test_bookmarks(client):
    assert client.post("/api/v1/bookmarks", json={"name": "a", "lat": 95, "lon": 0}, headers=ui(client)).status_code == 400
    b = client.post("/api/v1/bookmarks", json={"name": "a", "lat": 30, "lon": 34, "zoom": 9}, headers=ui(client)).json()
    assert client.get("/api/v1/bookmarks").json()[0]["name"] == "a"
    assert client.delete(f"/api/v1/bookmarks/{b['id']}", headers=ui(client)).json()["ok"]


def test_measure_endpoint(client):
    r = client.get("/api/v1/geo/measure?lat1=0&lon1=179.9&lat2=0&lon2=-179.9").json()
    assert 22000 < r["distance_m"] < 23000 and abs(r["bearing_deg"] - 90) < 1e-6
    assert client.get("/api/v1/geo/measure?lat1=91&lon1=0&lat2=0&lon2=0").status_code == 400


def test_non_loopback_requires_access_token(tmp_path):
    c = cfgmod.Config(data_dir=str(tmp_path), host="192.0.2.10")
    app = create_app(c)
    with TestClient(app, base_url="http://192.0.2.10:8417") as tc:
        assert tc.get("/").status_code == 401
        assert tc.get("/login?key=wrong").status_code == 403
        assert tc.get(f"/login?key={app.state.ingest_token}").status_code == 200
        assert tc.get("/").status_code == 200


def test_home_station_proxy_host_and_frame_ancestors(tmp_path):
    c = cfgmod.Config(data_dir=str(tmp_path), extra_hosts=["homestation.local"],
                      frame_ancestors=["http://homestation.local:8080/", "javascript:alert(1)", "http://a b"])
    with TestClient(create_app(c), base_url="http://127.0.0.1:8417") as tc:
        r = tc.get("/", headers={"Host": "homestation.local"})
        assert r.status_code == 200
        csp = r.headers["content-security-policy"]
        assert "frame-ancestors 'self' http://homestation.local:8080;" in csp + ";" and "javascript" not in csp
        assert tc.get("/", headers={"Host": "other.local"}).status_code == 421
    with TestClient(create_app(cfgmod.Config(data_dir=str(tmp_path / "b"))), base_url="http://127.0.0.1:8417") as tc:
        assert tc.get("/").headers["content-security-policy"].endswith("frame-ancestors 'self'")


def _csp(tc):
    return tc.get("/").headers["content-security-policy"]


def test_online_maps_are_opt_in_and_persist(tmp_path):
    cfg = cfgmod.Config(data_dir=str(tmp_path))
    app = create_app(cfg)
    with TestClient(app, base_url="http://127.0.0.1:8417") as tc:
        h = {"X-M17Map-UI": app.state.ui_token}
        i = tc.get("/api/v1/info").json()
        assert i["online_maps"] is False and i["online_sources"] == [] and "https://" not in _csp(tc)
        assert tc.get("/").headers["referrer-policy"] == "no-referrer"
        assert tc.post("/api/v1/settings", json={"online_maps": True}).status_code == 403
        assert tc.post("/api/v1/settings", json={"online_maps": "yes"}, headers=h).status_code == 400
        assert tc.get("/api/v1/settings").json() == {}  # the rejected request stored nothing
        i = tc.post("/api/v1/settings", json={"online_maps": True}, headers=h).json()
        assert [s["id"] for s in i["online_sources"]] == ["osm-streets"]
        assert "img-src 'self' data: blob: https://tile.openstreetmap.org;" in _csp(tc)
        assert "connect-src 'self' ws: wss:;" in _csp(tc)
    with TestClient(create_app(cfgmod.Config(data_dir=str(tmp_path))), base_url="http://127.0.0.1:8417") as tc:
        assert tc.get("/api/v1/info").json()["online_maps"] is True


def test_operator_tile_sources_stay_and_cannot_break_the_csp(tmp_path):
    cfg = cfgmod.Config(data_dir=str(tmp_path), online_tile_sources=[
        {"id": "sat", "url": "https://sat.example/{z}/{x}/{y}.jpg", "kind": "satellite", "attribution": "Example"},
        {"id": "bad", "url": "https://x.example;script-src *;/{z}/{x}/{y}.png"},
        {"id": "plain", "url": "http://plain.example/{z}/{x}/{y}.png"}])
    with TestClient(create_app(cfg), base_url="http://127.0.0.1:8417") as tc:
        assert [(s["id"], s["kind"]) for s in tc.get("/api/v1/info").json()["online_sources"]] == [
            ("sat", "satellite"), ("bad", "streets")]
        csp = _csp(tc)
        assert "https://sat.example;" in csp and "script-src *" not in csp and "plain.example" not in csp
