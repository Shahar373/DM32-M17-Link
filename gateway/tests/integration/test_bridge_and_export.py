# SPDX-License-Identifier: MIT
"""Telegram files, voice fallback, telemetry summaries and per-chat permissions (mock Telegram only), exports and redaction. SIMULATION."""
from __future__ import annotations

import csv
import io
import json
import time
import zipfile

import pytest
from conftest import TG
from fastapi.testclient import TestClient
from vgw_fakes import wait_until

from m17link_vgw import _paths
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import RxFrame

pytestmark = pytest.mark.integration
OPEN = {"auth_required": False, "api_rate_per_min": 100000}
hd_only = pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")


@pytest.fixture
def make(make_cfg):
    def build(sub="bridge", route=None, tg=None, **k):
        k.setdefault("hddata", {})
        t = TG | {"routes": [{"chat_id": 5001, "station": "N0HD"} | (route or {})]} | (tg or {})
        cfg = make_cfg(sub, telegram=t, security=OPEN, **k)
        gw = Gateway(cfg)
        gw.backend.auto_traffic = False
        return gw, create_app(gw, static_dir="/nonexistent"), gw.telegram.api
    return build


def said(api, chat=5001):
    return [(s.get("text") or s.get("caption") or "").replace("\u2066", "").replace("\u2069", "") for s in api.to(chat)]


def user():
    return TG["allowed_users"][0] if TG.get("allowed_users") else TG["admin_users"][0]


@hd_only
def test_hd_data_goes_to_telegram_only_where_allowed(make):
    for sub, route, on, want in (("off", {"forward_files": True}, False, 0), ("noroute", {}, True, 0), ("on", {"forward_files": True}, True, 1)):
        gw, app, api = make(sub, route, hddata={"enabled": True, "partner": "N0HD", "speed": 0, "telegram": on})
        with TestClient(app) as c:
            for k in ("file", "position", "telemetry"):
                assert c.post(f"/api/v1/hddata/sim/{k}").status_code == 201
            wait_until(lambda: len(c.get("/api/v1/hddata").json()["received"]) == 3, what="objects", timeout=20)
            if want:
                wait_until(lambda: api.to(5001, "sendDocument"), what="the file", timeout=10)
            time.sleep(1)
            docs = api.to(5001, "sendDocument")
            assert len(docs) == want and (not want or docs[0]["bytes"] > 0 and "[SIM]" in docs[0]["caption"])
            assert "32.08" not in repr(api.sent) and "34.78" not in repr(api.sent)


@hd_only
def test_a_file_from_telegram_to_the_radio(make):
    gw, app, api = make(route={"forward_files": True}, hddata={"enabled": True, "partner": "N0HD", "speed": 0, "telegram": True})
    with TestClient(app) as c:
        api.user_file(user(), "מפה.txt", b"abc" * 100, chat_id=5001)
        wait_until(lambda: any("את הקובץ כולו" in t for t in said(api)), what="the outcome", timeout=20)
        t = c.get("/api/v1/hddata").json()["transfers"]
        assert len(t) == 1 and t[0]["state"] == "DELIVERED" and t[0]["peer"] == "N0HD"
        api.user_file(user(), "big", b"x" * (gw.cfg.hddata.max_file_bytes + 1), chat_id=5001)
        wait_until(lambda: any("גדול מ-" in t for t in said(api)), what="the refusal", timeout=10)
        assert len(c.get("/api/v1/hddata").json()["transfers"]) == 1


def test_files_are_refused_by_default(make):
    gw, app, api = make("nofiles")
    with TestClient(app):
        api.user_file(user(), "a.txt", b"abc", chat_id=5001)
        wait_until(lambda: any("אינם נשלחים לרדיו" in t for t in said(api)), what="the refusal", timeout=10)


def test_voice_refused_by_the_chat_goes_as_a_file(make):
    gw, app, api = make("voice")
    if not (gw.voice.codec.available and gw.voice.conv.available):
        pytest.skip("libcodec2 or ffmpeg is not installed")
    api.no_voice.add(5001)
    with TestClient(app):
        f = gw.backend.world.voice_frame(next(iter(gw.backend.world.stations)), time.time(), 1.0)
        gw.loop.call_soon_threadsafe(lambda: gw.loop.create_task(gw._dispatch(f)))
        wait_until(lambda: api.to(5001, "sendDocument"), what="the file", timeout=15)
        time.sleep(1)
        d = api.to(5001, "sendDocument")
        assert len(d) == 1 and d[0]["name"].endswith(".ogg") and d[0]["mime"] == "audio/ogg" and not api.to(5001, "sendVoice")
        r = next(r for r in gw.telegram.outbox() if r["kind"] == "voice_file")
        assert r["state"] == "SENT" and "as a file" in r["error"] and gw.telegram.counters["voice_as_file"] == 1


def test_a_chat_writes_only_where_it_may(make):
    gw, app, api = make("perm", {"station": "4X1ABC", "send_stations": ["4X1ABC"]})
    with TestClient(app) as c:
        for text in ("/send @ALL hello", "/send N0OTHER hello", "/send 4X1ABC allowed"):
            api.user_says(user(), text, chat_id=5001)
        wait_until(lambda: any("בתור ל-4X1ABC" in t for t in said(api)), what="the allowed one", timeout=10)
        assert [m["station_id"] for m in c.get("/api/v1/messages").json()] == ["4X1ABC"] and gw.telegram.counters["send_not_permitted"] == 2


def dt1(gw, src="4X1ABC", **k):
    from m17link import vdata
    from m17link.telemetry import devtel
    import struct
    body = devtel.encode(devtel.DT1(**k))
    dt1.n = getattr(dt1, "n", 0) + 1
    head = bytes([vdata.MAGIC, 9, 0]) + struct.pack(">H", dt1.n) + bytes([len(body)]) + body
    return RxFrame("rc23", src, gw.cfg.gateway.callsign, payload=head + struct.pack(">H", vdata.crc16(head)), simulated=True, rx_time=time.time())


def test_telemetry_summaries_are_rare_and_have_no_position(make):
    gw, app, api = make("tele", {"forward_telemetry": True})
    with TestClient(app) as c:
        for pct in (80, 79, 78):
            assert gw.rc23.ingest(dt1(gw, battery_pct=pct, battery_mv=7900))["accepted"], gw.rc23.stats()
        wait_until(lambda: any("סוללה 80%" in t for t in said(api)), what="the summary", timeout=10)
        time.sleep(1)
        assert sum("🔋" in t for t in said(api)) == 1
        # a station that never had a position is shown with its battery
        s = next(s for s in c.get("/api/v1/stations").json() if s["id"] == "4X1ABC")
        assert s["battery_pct"] == 78 and c.get("/api/v1/telemetry/field").status_code == 200
    gw, app, api = make("tele2")                                        # off by default
    with TestClient(app):
        assert gw.rc23.ingest(dt1(gw, battery_pct=80))["accepted"]
        time.sleep(1)
        assert not any("🔋" in t for t in said(api))


def test_file_names_cannot_break_the_request():
    from m17link_vgw.telegram.transport import header_name
    assert header_name('a"\r\nX-Evil: 1/../b') == "a___X-Evil: 1_.._b" and header_name("..") == "file" and header_name("דוח 1.txt") == "דוח 1.txt"


def test_message_export(make):
    gw, app, api = make("export")
    with TestClient(app) as c:
        for i, t in enumerate(('=HYPERLINK("x")', "שלום, עולם", "third")):
            gw.messages.inbound(RxFrame("text", "4X1ABC", "GW1TST", text=t, simulated=True, rx_time=time.time() - 10 + i, raw_id=str(i)))
        r = c.get("/api/v1/messages/export")
        rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
        assert [x["text"] for x in rows] == ['\'=HYPERLINK("x")', "שלום, עולם", "third"] and rows[0]["destination"] == "GW1TST"
        assert "attachment" in r.headers["content-disposition"] and rows[0]["simulated"] == "True"
        assert [m["text"] for m in c.get("/api/v1/messages/export?format=json&q=שלום").json()["messages"]] == ["שלום, עולם"]
        assert c.get("/api/v1/messages/export?format=txt&direction=out").text == "" and c.get("/api/v1/messages/export?format=exe").status_code == 422


def test_diagnostics_export_without_coordinates_or_tokens(make):
    gw, app, api = make("diag", gateway={"callsign": "GW1TST", "latitude": 31.896912, "longitude": 35.009534})
    with TestClient(app) as c:
        gw.log("warning", "test", "at 31.896912, 35.009534 with 123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", {"lat": 31.896912})
        gw.set_location_switch("export_coordinates", True, "test")
        for loc in ("remove", "keep"):
            z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/v1/diagnostics/export?location={loc}").content))
            text = "".join(z.read(n).decode() for n in z.namelist())
            assert ("31.896912" in text) == (loc == "keep") and "AAAAAAAAAAAAAAA" not in text
            assert {"receivers.json", "audio.json", "hddata.json"} <= set(z.namelist())
        d = c.get("/api/v1/diagnostics").json()
        assert d["receivers"]["primary"]["path"] == "simulator" and d["hddata"]["running"] is False
        json.dumps(d)
