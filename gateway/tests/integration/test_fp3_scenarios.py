# SPDX-License-Identifier: MIT
"""The FP3 scenarios from end to end. SIMULATION: a virtual DM32 and its handheld, the firmware's own report packets, mock Telegram.

SCENARIOS names the tests that show each one; test_every_scenario_has_its_tests keeps the table true."""
from __future__ import annotations

import io
import json
import re
import time
import wave
from pathlib import Path

import pytest
from conftest import TG
from fastapi.testclient import TestClient
from test_rc23_receive import FIELD, GW, dt1_body, env, golden
from vgw_fakes import wait_until

from m17link_vgw import _paths
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend

pytestmark = pytest.mark.integration
HERE = Path(__file__).parent
SCENARIOS = {
    1: ["test_fp3_scenarios.test_a_hebrew_text_reaches_the_page_and_telegram_once"],
    2: ["test_fp3_scenarios.test_a_telegram_text_reaches_the_radio_only_when_allowed", "test_bridge_and_export.test_a_chat_writes_only_where_it_may"],
    3: ["test_receivers.test_standard_voice_is_heard_live_and_kept", "browser/live_audio.mjs"],
    4: ["test_receivers.test_hd_live_reaches_the_voice_page", "test_hd_live_dm32.test_push_to_talk_both_ways", "test_hd_live_dm32.test_a_received_call_is_kept_bit_exact_and_nothing_is_written_during_it", "test_protocols.test_hd_live_in_the_simulator"],
    5: ["test_fp3_scenarios.test_position_and_telemetry_are_independent"],
    6: ["test_fp3_scenarios.test_position_and_telemetry_are_independent"],
    7: ["test_api_hddata_trx.test_a_file_survives_missing_fragments"],
    8: ["test_api_hddata_trx.test_the_cable_goes_during_a_burst", "test_fp21_dm32_readiness.test_cable_pulled_during_a_transmission_is_unknown_and_not_repeated_after_reconnect"],
    9: ["test_api_hddata_trx.test_a_restart_sends_nothing", "test_fp21_dm32_readiness.test_a_restart_never_sends_what_was_waiting", "test_restart_recovery.test_restart_holds_everything"],
    10: ["test_receivers.test_heard_by_both_is_one_message", "test_receivers.test_an_hd_live_call_heard_by_both_is_one_recording"],
    11: ["test_api_hddata_trx.test_receive_only_firmware_refuses", "test_api_hddata_trx.test_a_real_radio_stays_locked"],
    12: ["test_fp3_scenarios.test_unknown_versions_are_named", "test_dm32_device.test_firmware_that_is_not_m17link_is_unsupported_not_online"],
    13: ["browser/tests.mjs", "browser/hddata.mjs", "browser/live_audio.mjs"],
    14: ["test_oldsdr_tool.test_the_profiles_are_valid_and_careful", "test_fp21_dm32_readiness.test_switching_between_dm32_and_rsp1b_keeps_the_data_and_sends_nothing_old"],
    15: ["test_oldsdr_tool.test_install_switch_and_roll_back"],
}
STATION = "4X1ABC"


def test_every_scenario_has_its_tests():
    assert sorted(SCENARIOS) == list(range(1, 16))
    for refs in SCENARIOS.values():
        for r in refs:
            if r.startswith("browser/"):
                assert (HERE.parent / r).is_file(), r
            else:
                mod, name = r.split(".")
                assert re.search(rf"^(async )?def {name}\(", (HERE / f"{mod}.py").read_text(), re.M), r


def wav():
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(bytes(16000))
    return b.getvalue()


@pytest.fixture
def dm32(make_cfg):
    def make(sub="fp3", **k):
        k.setdefault("telegram", TG)
        cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": .1}, field={"station": STATION},
                       security={"auth_required": False, "api_rate_per_min": 100000}, **k)
        gw = Gateway(cfg, backend=Dm32SimBackend(cfg))
        return gw, create_app(gw, static_dir="/nonexistent"), gw.telegram.api
    return make


def on(gw):
    wait_until(lambda: gw.backend.state == "connected", what="the DM32", timeout=15)


def rows(c, direction):
    return [m for m in c.get("/api/v1/messages").json() if m["direction"] == direction]


def test_a_hebrew_text_reaches_the_page_and_telegram_once(dm32):
    gw, app, api = dm32()
    text = "שלום מהשטח, הכול בסדר 73"
    with TestClient(app) as c, c.websocket_connect("/api/v1/ws") as ws:
        on(gw)
        gw.backend.world.station(STATION).send(gw.cfg.gateway.callsign, text)
        while True:                                                       # the page is told without asking
            if text in json.dumps(ws.receive_json(), ensure_ascii=False):
                break
        wait_until(lambda: any(text in (s.get("text") or "") for s in api.to(5001)), what="Telegram", timeout=15)
        time.sleep(2)
        assert [(m["text"], m["station_id"]) for m in rows(c, "in")] == [(text, STATION)]
        assert sum(text in (s.get("text") or "") for s in api.sent) == 1


def test_whom_a_text_was_for(dm32):
    """To everybody, to this gateway, to another station: three different things."""
    gw, app, api = dm32("whom")
    with TestClient(app) as c:
        on(gw)
        for to, text in (("@ALL", "to everybody"), (gw.cfg.gateway.callsign, "to you"), ("4X5DEF", "to somebody else")):
            gw.backend.world.station(STATION).send(to, text)
            time.sleep(.2)
        wait_until(lambda: len(rows(c, "in")) == 2, what="two texts", timeout=30)
        time.sleep(3)
        got = {m["text"]: m["evidence"]["dst"] for m in rows(c, "in")}
        assert got == {"to everybody": "@ALL", "to you": gw.cfg.gateway.callsign}


def test_a_telegram_text_reaches_the_radio_only_when_allowed(dm32):
    gw, app, api = dm32()
    heard = lambda: [t["text"] for t in gw.backend.world.station(STATION).log.received]      # noqa: E731
    other = lambda: [t["text"] for t in gw.backend.world.station("4X5DEF").log.received]     # noqa: E731
    with TestClient(app) as c:
        on(gw)
        api.user_says(9999, "מאדם זר", chat_id=5001)                       # not on the list
        api.user_says(1001, "לפני האישור", chat_id=5001)
        wait_until(lambda: rows(c, "out"), what="the queued text", timeout=10)
        time.sleep(1.5)
        assert heard() == [] and rows(c, "out")[0]["state"] == "QUEUED"    # nobody has allowed transmitting yet
        assert c.post("/api/v1/radio/arm").status_code == 200
        wait_until(lambda: heard() == ["לפני האישור"], what="the handheld", timeout=30)
        assert other() == [] and len(rows(c, "out")) == 1 and "מאדם זר" not in repr(rows(c, "out"))
        wait_until(lambda: rows(c, "out")[0]["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), what="the radio's report of the end", timeout=10)


def test_position_and_telemetry_are_independent(make_cfg):
    cfg = make_cfg("reports", gateway={"callsign": GW}, field={"station": FIELD}, security={"auth_required": False, "api_rate_per_min": 100000}, telegram={"enabled": False})
    gw = Gateway(cfg)
    gw.backend.auto_traffic = False
    d1 = [raw for k, e, dst, raw in golden() if k == "d1" and dst == GW][0]
    dt1 = [raw for k, e, dst, raw in golden() if k == "dt1" and dst == GW][0]
    with TestClient(create_app(gw, static_dir="/nonexistent")) as c:
        def send(raw):
            r = c.post("/api/v1/telemetry/rc23/inject", json={"frames": [{"src": FIELD, "dst": GW, "hex": raw.hex()}]})
            assert r.status_code < 300, r.text

        def battery():
            r = c.get(f"/api/v1/stations/{FIELD}/telemetry/reports?kind=dt1").json()["reports"]
            return max(r, key=lambda x: x["id"])["fields"]["battery_mv"] if r else None

        def where():
            p = c.get(f"/api/v1/stations/{FIELD}").json().get("position")
            return p and (p["lat"], p["lon"], p["received_at"] if "received_at" in p else p.get("rx_time"))
        # no GPS at all: the battery is reported and goes on being reported, and no position is made up
        send(dt1)
        wait_until(lambda: battery() is not None, what="telemetry without a position", timeout=10)
        assert where() is None
        send(env(dt1[1], dt1_body(dt1, battery_mv=7400), 901))
        wait_until(lambda: battery() == 7400, what="the second report", timeout=10)
        assert where() is None
        # a position arrives: the battery stays what it was
        send(d1)
        wait_until(lambda: where() is not None, what="the position", timeout=10)
        at = where()
        assert battery() == 7400
        # telemetry again, still without coordinates: the position and its time stay
        send(env(dt1[1], dt1_body(dt1, battery_mv=7300), 902))
        wait_until(lambda: battery() == 7300, what="the third report", timeout=10)
        assert where() == at


@pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")
def test_unknown_versions_are_named(dm32):
    """A radio with a newer raw-frame interface, and a codec nobody has: both are said in words, and nothing is sent or replaced by guess."""
    from m17link_hd import rawif
    gw, app, _ = dm32("ver", hddata={"enabled": True, "source": "dm32", "partner": STATION, "transmit": True})
    state = lambda c: c.get("/api/v1/hddata").json()                         # noqa: E731
    with TestClient(app) as c:
        on(gw)
        wait_until(lambda: state(c)["radio"]["state"] == "listening", what="HELLO", timeout=15)
        r = c.post("/api/v1/hddata/voice", files={"audio": ("a.wav", wav())}, data={"to": STATION, "codec": "amr_9000"})
        assert 400 <= r.status_code < 500 and "amr_9000" in r.text
        radio = gw.hddata.session.radio
        real = radio._message
        radio._message = lambda op, b: real(op, bytes([rawif.VERSION + 1]) + b[1:] if op == rawif.HELLO_REPLY else b)
        c.post("/api/v1/radio/arm")
        wait_until(lambda: state(c)["radio"]["state"] == "unsupported", what="the refusal", timeout=30)
        assert str(rawif.VERSION + 1) in state(c)["radio"]["problem"]
        assert not state(c)["info"]["tx"]["possible"] and state(c)["info"]["tx"]["problem"] == "radio_not_ready"
