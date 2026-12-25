# SPDX-License-Identifier: MIT
"""HD LIVE through the DM32's cable, both ways, against a simulated radio (radio/dm32/hdsim.LivePeer). SIMULATION: no port, no radio, no Telegram. Where a
codec is needed a stub stands in for IMBE (fixtures/hd_stub.py), and received frames are random bits, not speech."""
from __future__ import annotations

import json
import random
import threading
import time

import pytest
from conftest import TG
from fastapi.testclient import TestClient
from hd_stub import build
from vgw_fakes import wait_until

from m17link_vgw import _paths
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.dm32.hdvoice import CallRefused, HdVoice
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend

pytestmark = [pytest.mark.integration, pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")]
LIVE = {"enabled": True, "transmit": True}


@pytest.fixture
def codec(tmp_path, monkeypatch):
    lib = build(tmp_path)
    if not lib:
        pytest.skip("no C compiler for the codec stub")
    monkeypatch.setenv("M17LINK_HD_MBE", lib)
    return lib


@pytest.fixture
def rig(make_cfg):
    def make(sub="hdl", hdlive=None, hd_live=None, **k):
        k["security"] = {"auth_required": False, "api_rate_per_min": 100000}
        k.setdefault("telegram", TG)
        cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True}, field={"station": "4X1ABC"}, hdlive=LIVE | (hdlive or {}), **k)
        gw = Gateway(cfg, backend=Dm32SimBackend(cfg, hd_live=hd_live))
        return gw, create_app(gw, static_dir="/nonexistent")
    return make


def row(c):
    return next(x for x in c.get("/api/v1/protocols").json()["items"] if x["id"] == "hd_live")


def ready(gw, c, arm=True):
    wait_until(lambda: not gw.backend.hd_live_problem("rx"), what="V_INFO", timeout=15)
    if arm:
        assert c.post("/api/v1/radio/arm").status_code == 200
        gw.backend.world.gateway_radio.armed = True
        wait_until(lambda: gw.scheduler.check().allowed, what="arming", timeout=15)


def sim(c, action, value=None):
    r = c.post("/api/v1/radio/dm32/sim", json={"action": action, "value": value})
    assert r.status_code == 200, r.text


def units(n, seed=1):
    return random.Random(seed).randbytes(22 * n)


def voices(c, direction="in"):
    return c.get(f"/api/v1/voice?direction={direction}").json()["items"]


class Speaker:
    """The browser: sends 40 ms of PCM every 40 ms from a thread until told to stop."""

    def __init__(self, ws, level=2000):
        self.ws, self.on = ws, threading.Event()
        self.pcm = (level).to_bytes(2, "little", signed=True) * 320
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        t = time.monotonic()
        while not self.on.is_set():
            self.ws.send_bytes(self.pcm)
            t += .04
            time.sleep(max(0, t - time.monotonic()))

    def stop(self, tell=True):
        self.on.set()
        self.t.join()
        if tell:
            self.ws.send_text('{"type": "stop"}')


def start(ws, dst="4X1ABC", codec="imbe_4400"):
    ws.send_text(json.dumps({"type": "start", "dst": dst, "codec": codec}))


def test_a_received_call_is_kept_bit_exact_and_nothing_is_written_during_it(rig, codec):
    gw, app = rig(telegram=TG)
    with TestClient(app) as c:
        ready(gw, c, arm=False)
        assert row(c)["rx"] == {"state": "simulated", "why": ""}
        r, f = gw.backend.live_radio, units(60)
        r.drop_units = {7, 8}
        # a late answer to a start-up request counts as the radio talking on its own; only writes from here on are the call's
        before = gw.backend.watch.counters["writes_while_radio_sending"]
        r.hear(f, src="4X1ABC", dst="@ALL")
        wait_until(lambda: gw.backend.hdvoice.receiving, what="the call", timeout=5)
        assert gw.backend.line_decision().may_write is False
        wait_until(lambda: voices(c), what="the recording", timeout=15)
        v = voices(c)[0]
        assert (v["station_id"], v["dst"], v["codec"], v["protocol"], v["duration_s"], v["simulated"]) == ("4X1ABC", "@ALL", "imbe_4400", "hd_live", 2.4, True)
        rx = v["evidence"]["receiver"]
        assert rx["lost_at"] == [7, 8] and rx["frames_missing"] == 2 and rx["source"] == "hd_live_dm32" and not rx["tail_unknown"]
        path = gw.db.one("SELECT c2_path FROM voice WHERE id=?", (v["id"],))["c2_path"]
        with open(path, "rb") as h:
            got = h.read()
        assert got[:7 * 22] == f[:7 * 22] and got[9 * 22:] == f[9 * 22:] and got[7 * 22:9 * 22] == bytes(44)
        assert c.get(f"/api/v1/voice/{v['id']}/audio?format=wav").status_code == 200
        assert r.stats["writes_while_handing_over"] == 0 and gw.backend.watch.counters["writes_while_radio_sending"] - before == 0
        # the radio still holds the session, and the next call is heard as well
        r.drop_units = set()
        r.hear(units(30, 2))
        wait_until(lambda: len(voices(c)) == 2, what="the next call", timeout=15)


@pytest.mark.parametrize("have_codec", [True, False])
def test_a_received_call_goes_to_telegram_as_a_voice_message(rig, codec, monkeypatch, have_codec):
    """Mock Telegram. Without the codec there is nothing to hear, so nothing is sent in its place."""
    if not have_codec:
        monkeypatch.setenv("M17LINK_HD_MBE", "/nonexistent/no-codec.so")
    gw, app = rig("hdltg", telegram=TG)
    with TestClient(app) as c:
        if not gw.voice.conv.available:
            pytest.skip("ffmpeg is not installed")
        ready(gw, c, arm=False)
        gw.backend.live_radio.hear(units(60), src="4X1ABC", dst="@ALL")
        wait_until(lambda: voices(c), what="the recording", timeout=15)
        sent = lambda: [x for x in gw.telegram.api.sent if x.get("method", x.get("kind", "")) in ("sendVoice", "voice")]
        if have_codec:
            wait_until(sent, what="Telegram", timeout=10)
        time.sleep(1.5)
        assert len(sent()) == int(have_codec), gw.telegram.api.sent
        assert bool(voices(c)[0]["error"]) is not have_codec


def test_a_call_whose_end_is_lost(rig):
    gw, app = rig("lost")
    with TestClient(app) as c:
        ready(gw, c, arm=False)
        gw.backend.live_radio.hear(units(20), first=12, end=False)
        wait_until(lambda: voices(c), what="the recording", timeout=15)
        rx = voices(c)[0]["evidence"]["receiver"]
        assert rx["tail_unknown"] and rx["end_reason"] == "signal lost" and rx["frames_lead_missing"] == 12 and rx["late_entry"]


def test_push_to_talk_both_ways(rig, codec):
    gw, app = rig("ptt")
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        ready(gw, c)
        p = c.get("/api/v1/audio").json()["ptt"]
        assert p["available"] and p["codecs"] == ["imbe_4400"] and p["simulated"]
        start(ws)
        s = Speaker(ws)
        try:
            assert ws.receive_json()["state"] == "asking"
            assert ws.receive_json()["state"] == "on_air"
            time.sleep(1.5)
        finally:
            s.stop()
        e = ws.receive_json()
        assert e["type"] == "end" and e["why"] == "released" and e["simulated"] and 1.3 < e["seconds"] < 2.5, e
        air = gw.backend.live_radio.on_air_calls
        assert len(air) == 1 and air[0]["state"] == "done" and air[0]["dst"] == "4X1ABC" and gw.backend.live_radio.stats["begins"] == 1
        v = voices(c, "out")[0]
        with open(gw.db.one("SELECT c2_path FROM voice WHERE id=?", (v["id"],))["c2_path"], "rb") as h:
            assert h.read() == b"".join(air[0]["units"])                               # what was encoded is what was on air
        assert v["codec"] == "imbe_4400" and v["state"] == "TRANSMITTED" and v["simulated"] and v["evidence"]["radio"]["filled"] == 0
        assert gw.gate.tx_last_hour() == 1 and gw.backend.state == "connected"
        wait_until(lambda: voices(c), what="the partner's answer", timeout=20)
        assert voices(c)[0]["station_id"] == "4X1ABC"


@pytest.mark.parametrize("change,why", [(("hd_mode", "standard"), "radio_mode"), (("disarm", None), "device_not_ready"), (("inhibit", True), "device_inhibited")])
def test_what_the_radios_operator_decided_holds(rig, codec, change, why):
    gw, app = rig("no" + change[0])
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        ready(gw, c)
        sim(c, *change)
        start(ws)
        r = ws.receive_json()
        # the gateway may learn it from the radio's status or from its V_INFO, whichever is newer: both refuse before V_BEGIN
        assert r["type"] == "refused" and r["reason"] in (why, "radio_not_armed", "tx_inhibited", "arm_expired"), r
        assert gw.backend.live_radio.stats["begins"] == 0 and not voices(c, "out") and gw.gate.tx_last_hour() == 0


def test_a_busy_channel_is_not_talked_over_and_nothing_is_kept(rig, codec):
    gw, app = rig("busy")
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        ready(gw, c)
        m = gw.backend.world.gateway_radio.medium
        start(ws)
        s = Speaker(ws)
        real, m.busy = m.busy, lambda exclude=None: True if gw.backend.live_radio.call else real(exclude)       # taken just as we ask
        try:
            assert ws.receive_json()["state"] == "asking"
            r = ws.receive_json()
        finally:
            m.busy = real
            s.stop()
        assert r["type"] == "refused" and r["reason"] == "channel_busy"
        assert gw.backend.live_radio.on_air_calls == [] and not voices(c, "out") and gw.gate.tx_last_hour() == 0


@pytest.mark.parametrize("fault,why", [("inhibit", "gate:device_inhibited"), ("ptt", "audio_too_late"), ("unplug", "link_lost")])
def test_a_call_that_is_cut(rig, codec, fault, why):
    gw, app = rig("cut" + fault)
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        ready(gw, c)
        start(ws)
        s = Speaker(ws)
        try:
            assert [ws.receive_json()["state"] for _ in range(2)] == ["asking", "on_air"]
            time.sleep(.8)
            sim(c, fault, True if fault != "ptt" else 1.0)
            r = ws.receive_json()
        finally:
            s.stop()
        ok = {why} | ({"tx_inhibited", "not_armed"} if fault == "inhibit" else {"radio_silent"} if fault == "unplug" else {"radio_silent"})
        assert r["type"] in ("end", "refused") and (r.get("why") or r.get("reason")) in ok, r
        assert gw.ptt.active is None and gw.backend.live_radio.stats["begins"] == 1                              # and it does not begin again by itself


def test_no_other_codec_takes_its_place(rig, codec, monkeypatch):
    gw, app = rig("codec")
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        ready(gw, c)
        start(ws, codec="codec2_3200")
        assert ws.receive_json()["reason"] == "codec_not_supported"
        monkeypatch.setenv("M17LINK_HD_MBE", "/nonexistent.so")
        start(ws)
        assert ws.receive_json()["reason"] == "imbe_unavailable"
        from m17link_vgw.audio import wav_bytes
        import numpy as np
        wav = wav_bytes(np.full(8000, 3000, np.int16))
        r = c.post("/api/v1/voice", data={"station": "4X1ABC", "codec": "imbe_4400"}, files={"audio": ("a.wav", wav)})
        assert r.status_code == 409 and r.json()["error"] == "hd_live_unavailable" and not voices(c, "out")
        assert gw.backend.live_radio.stats["begins"] == 0


class SteadyClock:
    """The simulated radio's time, in small steps: a runner that stops the process for longer than the radio's buffer holds
    does not move the radio ahead of the gateway, which would make it fill in silence."""
    STEP = .02

    def __init__(self):
        self.real = self.now = time.monotonic()

    def __call__(self):
        real = time.monotonic()
        self.now += min(real - self.real, self.STEP)
        self.real = real
        return self.now


def test_a_recorded_message_goes_out_as_hd_live(rig, codec):
    import numpy as np

    from m17link_vgw.audio import wav_bytes
    gw, app = rig("rec", hdlive={"outbound": "imbe_4400"})
    with TestClient(app) as c:
        ready(gw, c)
        gw.backend.live_radio.echo = False
        gw.backend.live_radio.clock = SteadyClock()
        sim(c, "hd_mode", "hd_data")
        wait_until(lambda: gw.backend.hdvoice.state_problem() == "radio_mode", what="the radio's new mode", timeout=15)
        r = c.post("/api/v1/voice", data={"station": "4X1ABC"}, files={"audio": ("a.wav", wav_bytes(np.arange(16000, dtype=np.int16)))})
        assert r.status_code == 201 and r.json()["codec"] == "imbe_4400", r.text
        i = r.json()["id"]

        def now():
            return next(v for v in voices(c, "out") if v["id"] == i)
        wait_until(lambda: now()["error"] == "waiting: radio_mode", what="the reason", timeout=10)
        assert gw.backend.live_radio.stats["begins"] == 0
        sim(c, "hd_mode", "hd_live")
        wait_until(lambda: now()["state"] not in ("QUEUED", "TRANSMITTING"), what="the end", timeout=30)
        v, air = now(), gw.backend.live_radio.on_air_calls
        assert v["state"] == "TRANSMITTED" and v["evidence"]["transmitted"] == "radio_reported", v
        with open(gw.db.one("SELECT c2_path FROM voice WHERE id=?", (i,))["c2_path"], "rb") as h:
            assert len(air) == 1 and h.read() == b"".join(air[0]["units"]) and len(air[0]["units"]) == 50


def test_firmware_without_it_is_told_apart_and_left_alone(rig, codec):
    gw, app = rig("oldfw", hd_live=False)
    seen = []
    base = gw.backend.world.gateway_radio._on_frame
    gw.backend.world.gateway_radio._on_frame = lambda f, now: (seen.append(f.port), base(f, now))[1]
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        wait_until(lambda: gw.backend.hd_live_problem("rx") == "firmware_no_hd_live", what="the capabilities", timeout=15)
        time.sleep(.5)
        assert 3 not in seen                                                  # nothing is asked of a firmware that did not announce it
        t = row(c)
        assert t["rx"] == t["tx"] == {"state": "no", "why": "firmware_no_hd_live"}
        start(ws)
        r = ws.receive_json()
        assert r["reason"] == "live_voice_unavailable" and r["detail"] == "firmware_no_hd_live"
        assert c.get("/api/v1/audio").json()["ptt"]["reason"] == "firmware_no_hd_live"
        assert c.get("/api/v1/health").status_code == 200


def test_it_shares_the_port_with_hd_data(rig, codec):
    gw, app = rig("both", hddata={"enabled": True, "source": "dm32", "partner": "N0HD", "transmit": True})
    with TestClient(app) as c:
        ready(gw, c)
        gw.backend.live_radio.hear(units(25))
        wait_until(lambda: voices(c), what="the call", timeout=15)
        sim(c, "hd_mode", "hd_data")
        wait_until(lambda: c.get("/api/v1/hddata").json()["radio"]["state"] == "listening", what="HELLO", timeout=15)
        i = c.post("/api/v1/hddata/text", json={"text": "beside the voice"}).json()["id"]

        def t():
            return next(t for t in c.get("/api/v1/hddata").json()["transfers"] if t["id"] == i)
        wait_until(lambda: t()["final"], what="the transfer", timeout=30)
        assert t()["state"] == "DELIVERED" and c.get("/api/v1/hddata").json()["radio"]["bad_messages"] == 0


def test_a_real_radio_needs_the_written_decision():
    from m17link_hd import liveif as L
    for real in (False, True):
        v = HdVoice(lambda f: None, lambda *a, **k: None, simulated=False, transmit=True, real=real)
        v.received(L.pack(L.INFO, bytes([1, L.CAN_TX | L.ARMED | L.LIVE, 1, 22, 8, 4, 32, 30])))
        assert v.tx_problem() == ("" if real else "real_tx_off")
        v._out.clear()
        if real:
            v.open("4X1ABC")
        else:
            with pytest.raises(CallRefused):
                v.open("4X1ABC")
        assert bool(v._out) is real


def test_the_configuration(make_cfg):
    dm = {"backend": "dm32", "tx_enabled": True}
    c = make_cfg("a", radio=dm).hdlive
    assert not (c.enabled or c.transmit or c.real_transmit) and c.outbound == "codec2"
    for radio, h in ((dm, {"transmit": True}), (dm | {"tx_enabled": False}, LIVE), (dm, {"enabled": True, "real_transmit": True}),
                     (dm, {"enabled": True, "outbound": "imbe_4400"}), ({"backend": "simulator"}, {"enabled": True})):
        with pytest.raises(ValueError, match="hdlive"):
            make_cfg("b", radio=radio, hdlive=h)


def test_units_the_radio_filled_with_silence_are_on_the_voice_item(rig, codec):
    """S4-10: some of the data never reaches the simulated radio, which fills their places. Sent, but not whole, and said so."""
    import numpy as np
    from m17link_hd import liveif

    from m17link_vgw.audio import wav_bytes
    gw, app = rig("filled", hdlive={"outbound": "imbe_4400"})
    with TestClient(app) as c:
        ready(gw, c)
        radio = gw.backend.live_radio
        radio.echo, radio.clock = False, SteadyClock()
        take, lost = radio.message, []

        def lossy(op, body):
            if op == liveif.DATA and len(lost) < 1 and int.from_bytes(body[2:4], "big") >= 10:
                lost.append((len(body) - 4) // liveif.UNIT)
                return
            take(op, body)
        radio.message = lossy
        r = c.post("/api/v1/voice", data={"station": "4X1ABC"}, files={"audio": ("a.wav", wav_bytes(np.arange(16000, dtype=np.int16)))})
        i = r.json()["id"]

        def now():
            return next(v for v in voices(c, "out") if v["id"] == i)
        wait_until(lambda: now()["state"] not in ("QUEUED", "TRANSMITTING"), what="the end", timeout=30)
        v = now()
        assert lost and v["state"] == "TRANSMITTED", v
        assert v["evidence"]["filled_units"] == lost[0], (v["evidence"], lost)
