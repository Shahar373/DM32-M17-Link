# SPDX-License-Identifier: MIT
"""Other API surfaces: track export content types, the diagnostics ZIP (redacted: no tokens, bearer strings or bot
tokens), request body limit (413), offline map tiles from the bundled Natural Earth MBTiles, settings (location
sharing) and station edits, voice upload, radio arm on the simulator, and the response security headers.
"""
from __future__ import annotations

import io
import json
import os
import zipfile

from conftest import tokens_for
from fastapi.testclient import TestClient
from vgw_fakes import wait_sent, wait_until

from m17link_vgw.audio import Converter, speech_like_pcm

FAKE_BOT_TOKEN = "987654321:AAFakeBotTokenForRedactionTest_0123456789"


def test_track_exports(client):
    client.gw.set_location_switch("export_coordinates", True, "test")
    for _ in range(3):
        client.post("/api/v1/sim", json={"action": "position", "station": "4X1ABC"})
    exp = {"gpx": "application/gpx+xml", "geojson": "application/geo+json", "csv": "text/csv"}
    for fmt, ctype in exp.items():
        r = client.get("/api/v1/tracks/4X1ABC/export", params={"fmt": fmt})
        assert r.status_code == 200
        assert r.headers["content-type"].split(";")[0] == ctype
        assert f'filename="track-4X1ABC.{fmt}"' in r.headers["content-disposition"]
    assert json.loads(client.get("/api/v1/tracks/4X1ABC/export", params={"fmt": "geojson"}).text)["type"] == \
        "FeatureCollection"
    assert client.get("/api/v1/tracks/4X1ABC/export", params={"fmt": "csv"}).text.count("\n") >= 2
    assert client.get("/api/v1/tracks/4X1ABC/export", params={"fmt": "kml"}).status_code == 422


def test_diagnostics_export_is_redacted(sim_app, tmp_path):
    tg_tok = tmp_path / "tg_token"
    tg_tok.write_text(FAKE_BOT_TOKEN)
    os.chmod(tg_tok, 0o600)
    gw, app = sim_app("diag", security={"auth_required": True},
                      telegram={"enabled": True, "mode": "mock", "token_file": str(tg_tok)})
    admin = tokens_for(gw).create("alice", "admin")
    with TestClient(app) as c:
        h = {"Authorization": f"Bearer {admin}"}
        # secrets that reached the logs anyway (e.g. a library's exception text), raw in the database
        gw.db.insert("events", {"at": 1.0, "level": "error", "kind": "telegram",
                                "message": f"POST https://api.telegram.org/bot{FAKE_BOT_TOKEN}/sendMessage failed",
                                "data": json.dumps({"authorization": f"Bearer {admin}", "token": admin,
                                                    "note": f"Bearer {admin}"})})
        gw.log("error", "test", f"logged with token {FAKE_BOT_TOKEN}", {"api_key": "k-secret-1"})
        r = c.get("/api/v1/diagnostics/export", headers=h)
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        z = zipfile.ZipFile(io.BytesIO(r.content))
        names = set(z.namelist())
        assert {"config.json", "status.json", "radio.json", "events.json", "counters.json", "README.txt"} <= names
        blob = "".join(z.read(n).decode("utf-8") for n in names)
        for secret in (FAKE_BOT_TOKEN, FAKE_BOT_TOKEN.split(":")[1], admin, "k-secret-1", str(tg_tok)):
            assert secret not in blob
        assert "[redacted]" in blob
        cfg = json.loads(z.read("config.json"))
        assert cfg["telegram"]["token_file"] is True
        tg = c.get("/api/v1/telegram", headers=h).json()
        assert tg["config"]["token_configured"] is True and FAKE_BOT_TOKEN not in json.dumps(tg)
        assert str(tg_tok) not in c.get("/api/v1/settings", headers=h).text


def test_body_too_large(sim_app):
    gw, app = sim_app("big", server={"max_body_bytes": 1000})
    with TestClient(app) as c:
        r = c.post("/api/v1/messages", content=b"{" + b" " * 2000 + b"}",
                   headers={"content-type": "application/json"})
        assert r.status_code == 413 and r.json()["error"] == "too_large"
        assert gw.db.scalar("SELECT COUNT(*) FROM messages") == 0
        assert c.post("/api/v1/messages", json={"station": "4X1ABC", "text": "small"}).status_code == 201


def test_bundled_map_tile(client):
    maps = client.get("/api/v1/maps").json()
    ids = [s["id"] for s in maps["sources"]]
    assert maps["default"] in ids
    src = next(s for s in maps["sources"] if s["bundled"])
    r = client.get(f"/tiles/{src['id']}/1/1/0.png")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert client.get(f"/tiles/{src['id']}/1/9/9.png").status_code == 204       # outside the grid: no tile
    assert client.get("/tiles/nope/1/1/0.png").status_code == 204


def test_online_maps_are_off_by_default(client):
    r = client.get("/api/v1/maps")
    assert r.json()["online_sources"] == []
    assert "img-src 'self' data: blob:;" in r.headers["content-security-policy"]
    assert "https:" not in r.headers["content-security-policy"]


def test_online_maps_allow_only_the_configured_hosts(sim_app):
    own = {"id": "mine", "name": "Mine", "url": "https://Tiles.example.org:8443/a/{z}/{x}/{y}.png?key=k",
           "attribution": "(c) Example"}
    for maps, hosts in (({"online": True}, ["https://tile.openstreetmap.org"]),
                        ({"online": True, "osm": False, "online_sources": [own]}, ["https://tiles.example.org:8443"]),
                        ({"online": False, "online_sources": [own]}, [])):
        _, app = sim_app("maps", maps=maps)
        with TestClient(app) as c:
            r = c.get("/api/v1/maps")
            assert [s["url"].split("/")[2].lower() for s in r.json()["online_sources"]] == [h[8:] for h in hosts]
            assert all(s["attribution"] for s in r.json()["online_sources"])
            csp = r.headers["content-security-policy"]
            img = next(d for d in csp.split("; ") if d.startswith("img-src"))
            assert img.split()[1:] == ["'self'", "data:", "blob:", *hosts]
            assert csp.count("https://") == len(hosts)          # images only: no script, no connection


def test_unknown_delivery_is_counted_while_it_lasts(client):
    gw = client.gw
    client.post("/api/v1/radio/inhibit", params={"on": "true"})
    m = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "x"}).json()
    gw.db.execute("UPDATE messages SET state='DELIVERY_UNKNOWN' WHERE id=?", (m["id"],))
    d = client.get("/api/v1/dashboard").json()
    assert d["unknown"] == {"messages": 1, "voice": 0} and d["recovery"]["messages"]["delivery_unknown"] == 0
    assert "delivery_unknown" in {a["code"] for a in d["status"]["alerts"]}
    client.post(f"/api/v1/messages/{m['id']}/cancel")
    assert client.get("/api/v1/dashboard").json()["unknown"]["messages"] == 0


def test_settings_location_sharing(client):
    gw = client.gw
    assert client.get("/api/v1/settings").json()["runtime"]["location_sharing"] is False
    r = client.post("/api/v1/settings", json={"location_sharing": True})
    assert (r.status_code, r.json()["error"]) == (409, "confirmation_required") and gw.cfg.location.sharing_enabled is False
    r = client.post("/api/v1/settings", json={"location_sharing": True, "confirm": True, "quick_messages": ["  ", "בסדר", "x" * 300]})
    assert r.status_code == 200
    assert gw.cfg.location.sharing_enabled is True
    # run time only: nothing is persisted, so a restart returns to the configuration file (off by default)
    assert gw.db.kv_get("location.sharing_enabled") is None
    assert gw.cfg.messaging.quick_messages == ["בסדר", "x" * 120]
    ev = gw.db.all("SELECT message FROM events WHERE kind='settings'")
    assert any("location sharing ON" in e["message"] and "until restart" in e["message"] for e in ev)


def test_station_patch_and_backup_restore(client):
    client.post("/api/v1/sim", json={"action": "text", "station": "4X5DEF", "text": "hi"})
    r = client.patch("/api/v1/stations/4X5DEF", json={"display_name": "דנה", "allow_tx": False})
    assert r.status_code == 200 and r.json()["display_name"] == "דנה" and r.json()["allow_tx"] is False
    r = client.post("/api/v1/messages", json={"station": "4X5DEF", "text": "blocked"})
    assert r.status_code == 403 and r.json()["error"] == "station_blocked"
    assert client.patch("/api/v1/stations/NOBODY", json={"notes": "x"}).status_code == 404
    b = client.get("/api/v1/settings/backup").json()
    assert b["format"] == "m17link-vgw-backup/1"
    client.patch("/api/v1/stations/4X5DEF", json={"display_name": "other", "allow_tx": True})
    assert client.post("/api/v1/settings/restore", json=b).json()["stations"] >= 1
    s = client.get("/api/v1/stations/4X5DEF").json()
    assert s["display_name"] == "דנה" and s["allow_tx"] is False
    assert client.post("/api/v1/settings/restore", json={"format": "other"}).status_code == 422


def test_voice_upload(client):
    ogg = Converter().to_ogg_opus(speech_like_pcm(1.5))
    r = client.post("/api/v1/voice", data={"station": "4X1ABC"}, files={"audio": ("v.ogg", ogg, "audio/ogg")})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    wait_until(lambda: client.gw.voice.get(vid)["state"] == "TRANSMITTED", timeout=10, what="voice TRANSMITTED")
    r = client.post("/api/v1/voice", data={"station": "4X1ABC"}, files={"audio": ("v.ogg", b"junk" * 10, "audio/ogg")})
    assert r.status_code == 422 and r.json()["error"] == "bad_audio"


def test_simulator_arm_and_inhibit(client):
    r = client.post("/api/v1/radio/arm")
    assert r.status_code == 200 and r.json()["physical"] is False
    r = client.post("/api/v1/radio/inhibit", params={"on": "true"})
    assert r.json()["inhibited"] is True
    assert client.get("/api/v1/status").json()["radio"]["tx_check"]["reason"] == "inhibited"
    m = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "inhibited"}).json()
    wait_until(lambda: client.get(f"/api/v1/messages/{m['id']}").json()["error"] == "waiting: inhibited",
               what="waiting: inhibited")
    assert client.gw.backend.tx_log == []
    client.post("/api/v1/radio/inhibit", params={"on": "false"})
    wait_sent(client, m["id"], what="sent after inhibit off")


def test_security_headers_and_no_ui(client):
    r = client.get("/")
    assert r.status_code == 200 and "not built" in r.json()["detail"]
    h = client.get("/api/v1/status").headers
    assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert client.get("/api/v1/openapi.json").status_code == 200
