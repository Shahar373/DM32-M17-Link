# SPDX-License-Identifier: MIT
"""HD LIVE and HD DATA through the RSP1B, the RSP1B beside a DM32, and live audio. SYNTHETIC IQ and a simulated DM32: no SDR, no radio, no Telegram.
The HD voice frames are random bits, not speech, and where a codec is needed a stub stands in for IMBE (fixtures/hd_stub.py)."""
from __future__ import annotations

import collections
import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from conftest import TG
from fastapi.testclient import TestClient
from hd_stub import build
from vgw_fakes import wait_until

from m17link_vgw import _paths
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
from m17link_vgw.radio.modem import M17Modulator
from m17link_vgw.radio.rsp1b import Rsp1bRxBackend

pytestmark = [pytest.mark.integration, pytest.mark.skipif(not _paths.have("m17link_sdr"), reason="sdr/ is not in this checkout")]
RATE, OFFSET = 250_000, 50_000
sys.path.append(str(Path(__file__).resolve().parents[3] / "sdr/benchmarks"))


class Tape:
    """An IQ source that a test feeds; silence otherwise. SYNTHETIC."""
    label, kind, device, serial = "SYNTHETIC", "tape", "tape (no hardware)", ""

    def __init__(self):
        self.q, self.rng, self.broken, self.opened = collections.deque(), np.random.default_rng(1), False, 0
        self.hd = lambda: None          # the HD reception that reads this tape, once the backend made it

    def open(self):
        if self.broken:
            raise OSError("SYNTHETIC receiver failure")
        self.opened += 1

    def close(self): pass
    def info(self): return {"rate": RATE, "gaps": 0, "overflows": 0}

    def put(self, z):
        for i in range(0, len(z), 12_500):
            self.q.append(z[i:i + 12_500])

    def read(self, timeout=1.0):
        from m17link_sdr.sources import Block
        if self.broken:
            raise OSError("SYNTHETIC receiver failure")
        n = 12_500
        # A radio delivers in real time; the tape is faster (silence 5 times, a call without any pause) and would overrun HD reception's
        # bounded queue on a loaded computer. So it waits while more than a second is queued there.
        end = time.monotonic() + timeout
        while (hd := self.hd()) is not None and hd.health()["queue_s"] > 1.0 and time.monotonic() < end:
            time.sleep(.01)
        if self.q:
            z = self.q.popleft()
        else:
            time.sleep(.01)
            z = np.zeros(n, np.complex64)
        z = z + .003 * (self.rng.standard_normal(len(z)) + 1j * self.rng.standard_normal(len(z)))
        return Block(z.astype(np.complex64), time.time())


def hd_iq(parts):
    import hd_air
    return hd_air.air(parts, rate=RATE, offset=OFFSET)


def addr(c):
    from m17link import bearer
    return bearer.encode_callsign(c)


@pytest.fixture
def sdr(make_cfg, tmp_path):
    def make(sub="sdr", rsp=None, hd=True, receiver="baseline", **k):
        k["security"] = {"auth_required": False, "api_rate_per_min": 100000} | k.get("security", {})
        k.setdefault("telegram", TG)
        cfg = make_cfg(sub, radio={"backend": "rsp1b", "receiver": receiver, "rsp1b": {"rx_source": "synthetic", "voice_record": True, "hd_live": hd, "hd_data": hd} | (rsp or {})},
                       field={"station": "N0FLD"}, hddata={"enabled": hd, "source": "rsp1b"} if hd else {}, **k)
        tape = Tape()
        rx = Rsp1bRxBackend(cfg, lambda: tape)
        tape.hd = lambda: rx.hd
        gw = Gateway(cfg, backend=rx)
        return gw, create_app(gw, static_dir="/nonexistent"), tape
    return make


def calls(c):
    return c.get("/api/v1/voice").json()["items"]


def up(gw):
    wait_until(lambda: gw.backend.state == "connected", what="the receiver", timeout=10)


@pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")
def test_hd_live_reaches_the_voice_page(sdr, tmp_path, monkeypatch):
    pytest.importorskip("scipy")
    lib = build(tmp_path)
    if lib is None:
        pytest.skip("no C compiler for the codec stub")
    import hd_air
    monkeypatch.setenv("M17LINK_HD_MBE", str(tmp_path / "missing.so"))
    sym, frames = hd_air.voice(50, src=addr("N0FLD"), dst=addr("GW1TST"))
    gw, app, tape = sdr()
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/live") as ws:
        up(gw)
        tape.put(hd_iq([sym]))
        wait_until(lambda: calls(c), what="the call", timeout=20)
        v = calls(c)[0]
        assert (v["codec"], v["protocol"], v["station_id"], v["dst"]) == ("imbe_4400", "hd_live", "N0FLD", "GW1TST")
        assert v["duration_s"] == pytest.approx(2.0, abs=.1) and v["simulated"] and v["loss"]["measured_frames"] == 0
        # without the codec: stored, said so, and not played as something else
        if "IMBE codec is not installed" in v["error"]:
            r = c.get(f"/api/v1/voice/{v['id']}/audio")
            assert r.status_code == 503 and r.json()["error"] == "codec_unavailable"
            first = [json.loads(ws.receive_text()) for _ in range(2)]
            assert [x["type"] for x in first] == ["start", "problem"] and first[0]["codec"] == "imbe_4400" and first[1]["problem"] == "codec_unavailable"
        raw = (Path(gw.voice.dir) / f"{v['id']}.imbe").read_bytes()
        sent = b"".join(b"".join(f) for f in frames)
        assert raw == sent[:len(raw)] and len(raw) >= 48 * 22                   # bit for bit what was on air
        monkeypatch.setenv("M17LINK_HD_MBE", lib)
        wav = c.get(f"/api/v1/voice/{v['id']}/audio")
        assert wav.headers["content-type"] == "audio/wav" and len(wav.content) == 44 + len(raw) // 22 * 640
        # a second call while somebody listens
        tape.put(hd_iq([sym]))
        units = 0
        while True:
            m = ws.receive()
            if m.get("bytes"):
                assert len(m["bytes"]) == 642
                units += 1
            elif json.loads(m["text"])["type"] == "end" and units:
                break
        assert units >= 48


@pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")
def test_hd_data_heard_by_the_sdr(sdr):
    import hd_air
    from m17link.telemetry import devtel
    from m17link_hd import objects as O
    obj = O.file("note.txt", "קובץ".encode() * 150, int(time.time()))
    tel = O.telemetry(devtel.DT1(battery_pct=55), int(time.time()))
    gw, app, tape = sdr()
    with TestClient(app) as c:
        up(gw)
        assert c.get("/api/v1/hddata").json()["info"]["tx"]["problem"] == "receive_only"
        parts = hd_air.transfer(obj.pack(), src=addr("N0FLD"), dst=addr("N0OTHER"))
        half = hd_air.transfer(obj.pack(), src=addr("N0FLD"), dst=addr("N0OTHER"), only=set(range(5)))
        tape.put(hd_iq(half))
        wait_until(lambda: gw.backend.hd.transfers, what="the transfer in progress", timeout=15)
        assert next(iter(gw.backend.hd.transfers.values()))["have"] == 5
        tape.put(hd_iq(parts))
        tape.put(hd_iq(parts))                                                  # the same object once more
        tape.put(hd_iq(hd_air.transfer(tel.pack(), src=addr("N0FLD"), dst=addr("GW1TST"), session=7)))
        wait_until(lambda: len(c.get("/api/v1/hddata").json()["received"]) == 2, what="two objects", timeout=30)
        d = c.get("/api/v1/hddata").json()
        assert [r["kind"] for r in d["received"]] == ["file", "telemetry"] and d["label"] == "SYNTHETIC" and not d["receipts"]
        assert c.get(f"/api/v1/hddata/received/{d['received'][0]['id']}/content").content == "קובץ".encode() * 150
        assert gw.rc23.latest("N0FLD", "dt1")["fields"]["battery_pct"] == 55
        assert c.post("/api/v1/hddata/text", json={"text": "x"}).status_code == 409


@pytest.mark.parametrize("receiver", ["baseline", "modem"])
def test_standard_voice_is_heard_live_and_kept(sdr, receiver):
    gw, app, tape = sdr(sub="v" + receiver, hd=False, receiver=receiver)
    if not gw.voice.codec.available:
        pytest.skip("libcodec2 is not installed")
    from m17link_vgw.audio import speech_like_pcm
    bits = gw.voice.codec.encode(speech_like_pcm(2.0), 3200)
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/live") as ws:
        up(gw)
        tape.put(M17Modulator(RATE, OFFSET).voice_iq("N0FLD", "@ALL", bits, 3200, .3))
        got, units, pcm = [], 0, []
        while "end" not in got:
            m = ws.receive()
            if m.get("bytes"):
                units += 1
                pcm.append(np.frombuffer(m["bytes"][2:], "<i2"))
            else:
                got.append(json.loads(m["text"])["type"])
        assert got[0] == "start" and units >= 47 and np.abs(np.concatenate(pcm).astype(float)).max() > 500
        wait_until(lambda: calls(c), what="the recording", timeout=10)
        v = calls(c)[0]
        assert v["codec"] == "codec2_3200" and v["has_audio"] and c.get(f"/api/v1/voice/{v['id']}/audio").status_code == 200


def test_the_receiver_can_be_lent(sdr):
    from m17link.devlock import DeviceLock, key_for
    gw, app, tape = sdr(hd=False)
    with TestClient(app) as c:
        up(gw)
        assert c.post("/api/v1/radio/rsp1b/release").json()["released"]
        assert gw.backend.state == "stopped" and any("released" in a["text"] for a in gw.alerts()) and not gw.claim.held
        assert c.get("/api/v1/messages").status_code == 200                      # the rest goes on
        c.post("/api/v1/radio/rsp1b/reclaim")
        up(gw)
        assert tape.opened == 2
    assert key_for("soapy", args="driver=sdrplay") and DeviceLock


# ---- DM32 + RSP1B ---------------------------------------------------------------------------------------------------------
@pytest.fixture
def dual(make_cfg):
    def make(sub="dual", rsp=None, **k):
        k.setdefault("telegram", TG)
        cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True, "rsp1b_monitor": True, "dm32": {"voice_rx": True},
                                   "rsp1b": {"rx_source": "synthetic", "voice_record": True} | (rsp or {}), "dual": {"hold_s": 1.0}},
                       field={"station": "4X1ABC"}, security={"auth_required": False, "api_rate_per_min": 100000}, **k)
        tape = Tape()
        rx = Rsp1bRxBackend(cfg, lambda: tape)
        tape.hd = lambda: rx.hd
        gw = Gateway(cfg, backend=Dm32SimBackend(cfg), monitor_backend=rx)
        return gw, create_app(gw, static_dir="/nonexistent"), tape
    return make


def both_up(gw):
    wait_until(lambda: gw.backend.state == "connected" and gw.monitor.ok, what="both receivers", timeout=15)


def texts(c):
    return sorted(m["text"] for m in c.get("/api/v1/messages").json() if m["direction"] == "in")


def test_heard_by_both_is_one_message(dual):
    """Same text over both receivers: one row, one Telegram message. What only one of them hears is kept too."""
    gw, app, tape = dual()
    mod = M17Modulator(RATE, OFFSET)
    with TestClient(app) as c:
        both_up(gw)
        tape.put(mod.text_iq("4X1ABC", "GW1TST", "שלום משניהם", .3))
        gw.backend.world.station("4X1ABC").send("GW1TST", "שלום משניהם")
        wait_until(lambda: gw.diversity.stats["both"] == 1, what="the pair", timeout=20)
        tape.put(mod.text_iq("4X1ABC", "GW1TST", "only the SDR", .3))
        gw.backend.world.station("4X1ABC").send("GW1TST", "only the DM32")
        wait_until(lambda: len(texts(c)) == 3, what="three texts", timeout=20)
        time.sleep(1.5)
        assert texts(c) == ["only the DM32", "only the SDR", "שלום משניהם"]
        paths = {m["text"]: m["evidence"]["path"] for m in c.get("/api/v1/messages").json()}
        assert paths == {"only the DM32": "dm32", "only the SDR": "rsp1b", "שלום משניהם": "dm32"}
        wait_until(lambda: repr(gw.telegram.api.sent).count("שלום משניהם") >= 1, what="Telegram", timeout=10)
        time.sleep(1)
        assert repr(gw.telegram.api.sent).count("שלום משניהם") == 1
        r = c.get("/api/v1/radio/receivers").json()
        assert r["diversity"]["rsp1b"]["duplicates"] == 1 and r["primary"]["path"] == "dm32" and r["monitor"]["path"] == "rsp1b"
        assert r["monitor"]["health"]["level"]["rssi_dbm"] is None


@pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")
def test_an_hd_live_call_heard_by_both_is_one_recording(dual, tmp_path, monkeypatch):
    """The DM32's copy came over the cable with gaps, the SDR's is whole: one recording, the better one. Then the SDR alone hears a call."""
    pytest.importorskip("scipy")
    lib = build(tmp_path)
    if lib is None:
        pytest.skip("no C compiler for the codec stub")
    import hd_air
    monkeypatch.setenv("M17LINK_HD_MBE", lib)
    sym, frames = hd_air.voice(50, src=addr("4X1ABC"), dst=addr("GW1TST"))
    unit = b"".join(b"".join(f) for f in frames)
    gw, app, tape = dual("duallive", hdlive={"enabled": True}, rsp={"hd_live": True})
    with TestClient(app) as c:
        both_up(gw)
        wait_until(lambda: not gw.backend.hd_live_problem("rx"), what="V_INFO", timeout=15)
        gw.backend.live_radio.drop_units = {5, 6, 7}
        tape.put(hd_iq([sym]))
        gw.backend.live_radio.hear(unit, src="4X1ABC", dst="GW1TST")
        wait_until(lambda: calls(c), what="the call", timeout=25)
        time.sleep(2)
        v, = calls(c)
        assert v["codec"] == "imbe_4400" and v["evidence"]["path"] == "rsp1b" and v["evidence"]["receiver"]["also_heard_by"] == "dm32"
        gw.backend.live_radio.drop_units = set()
        tape.put(hd_iq([hd_air.voice(50, src=addr("4X1ABC"), dst=addr("GW1TST"), seed=9)[0]]))
        wait_until(lambda: len(calls(c)) == 2, what="the SDR's own call", timeout=30)


@pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")
def test_an_overrun_of_hd_reception_is_counted_and_visible():
    pytest.importorskip("scipy")
    from m17link_vgw.radio.hdair import HdAir
    hd = HdAir(RATE, OFFSET, voice=True, data=False, on_frame=lambda f: None)
    try:
        hd.QUEUE_S = 0.0                                   # nothing fits: what a computer that is far too slow sees
        hd.feed(np.zeros(12_500, np.complex64))
        hd.feed(np.zeros(12_500, np.complex64))
        assert hd.health()["counters"]["overrun_blocks"] == 2 and hd.health()["queue_s"] == 0
    finally:
        hd.close()


def test_the_monitor_cannot_hurt_the_dm32(dual):
    gw, app, tape = dual()
    with TestClient(app) as c:
        both_up(gw)
        tape.broken = True
        wait_until(lambda: not gw.monitor.ok, what="the SDR's failure", timeout=10)
        assert gw.backend.state == "connected" and any(a["code"] == "monitor" for a in gw.alerts())
        gw.backend.world.station("4X1ABC").send("GW1TST", "the DM32 goes on")
        wait_until(lambda: texts(c) == ["the DM32 goes on"], what="reception", timeout=20)
        tape.broken = False
        wait_until(lambda: gw.monitor.ok, what="recovery", timeout=20)
        # the primary goes: the gateway says so, and nothing the SDR does makes transmitting possible
        assert c.post("/api/v1/radio/arm").status_code == 200
        assert c.post("/api/v1/radio/dm32/sim", json={"action": "unplug", "value": 1}).status_code == 200
        wait_until(lambda: gw.backend.state != "connected", what="the loss", timeout=15)
        assert gw.monitor.ok and gw.scheduler.check(channel=True).allowed is False
        assert any(a["code"] == "radio" for a in gw.alerts()) and not c.get("/api/v1/ready").json().get("ready", False)
        tape.put(M17Modulator(RATE, OFFSET).text_iq("4X1ABC", "GW1TST", "heard while unplugged", .3))
        wait_until(lambda: "heard while unplugged" in texts(c), what="the SDR's text", timeout=20)


def test_the_better_copy_of_a_call():
    """Unit level: which copy of a voice call is kept."""
    import asyncio
    from types import SimpleNamespace as NS

    from m17link_vgw.core.diversity import Diversity
    from m17link_vgw.radio.base import RxFrame
    cfg = NS(gateway=NS(callsign="GW1TST"), radio=NS(dual=NS(window_s=15.0, hold_s=.2)))
    bits = np.random.default_rng(1).bytes(16 * 100)

    def call(lost, data=bits, src="N0FLD"):
        d = bytearray(data)
        d[:16 * lost] = bytes(16 * lost)
        return RxFrame("voice", src, voice_frames=bytes(d), voice_mode=3200, voice_rx={"frames_missing": lost, "tail_unknown": False})

    async def run():
        out = []

        async def take(f):
            out.append(f)
        d = Diversity(cfg, take, monitor_ok=lambda: True)
        await d.on(call(20), "dm32")                       # gaps: it waits
        assert out == []
        await d.on(call(0), "rsp1b")
        assert [f.path for f in out] == ["rsp1b"] and out[0].voice_rx["also_heard_by"] == "dm32"
        await d.on(call(0), "dm32")                        # another call, complete: at once
        assert len(out) == 2 and out[1].path == "dm32"
        await d.on(call(3), "rsp1b")                       # its worse copy
        assert len(out) == 2
        other = np.random.default_rng(2).bytes(1600)
        await d.on(call(0, other), "dm32")                 # different speech right behind it is another call
        assert len(out) == 3
        # the same text twice is two messages, whichever way the four copies arrive
        for p in ("dm32", "dm32", "rsp1b", "rsp1b"):
            await d.on(RxFrame("text", "N0FLD", text="OK"), p)
        await asyncio.sleep(.4)
        assert sum(f.kind == "text" for f in out) == 2
        await d.on(RxFrame("text", "GW1TST", text="mine"), "rsp1b")
        await d.on(RxFrame("ack", "N0FLD", ack_for=3), "rsp1b")
        await asyncio.sleep(.3)
        assert d.stats["monitor_own_transmissions"] == 1 and d.stats["monitor_receipts_ignored"] == 1 and len(out) == 5
        await d.on(RxFrame("text", "N0FLD", text="late", ackreq=True), "rsp1b")
        await d.stop()
        assert out[-1].text == "late" and out[-1].ackreq is False
    asyncio.run(run())


# ---- live push-to-talk (SIMULATION) ------------------------------------------------------------------------------------------
@pytest.fixture
def ptt(make_cfg):
    def make(**k):
        k["security"] = {"auth_required": False, "api_rate_per_min": 100000} | k.get("security", {})
        cfg = make_cfg(k.pop("sub", "ptt"), **k)
        gw = Gateway(cfg)
        gw.backend.auto_traffic = False
        if not gw.voice.codec.available:
            pytest.skip("libcodec2 is not installed")
        return gw, create_app(gw, static_dir="/nonexistent")
    return make


def unit(i):
    return (6000 * np.sin(np.arange(320 * i, 320 * i + 320) * .3)).astype("<i2").tobytes()


def test_push_to_talk_both_ways(ptt):
    gw, app = ptt()
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws, c.websocket_connect("/api/v1/audio/live") as ear:
        ws.send_json({"type": "start", "dst": "@ALL", "codec": "codec2_3200"})
        assert ws.receive_json()["state"] == "on_air"
        assert gw.scheduler.channel()[1] == "channel_busy" and gw.backend.state == "tx"
        for i in range(25):
            ws.send_bytes(unit(i))
            time.sleep(.04)
        ws.send_json({"type": "stop"})
        r = ws.receive_json()
        assert (r["type"], r["why"], r["seconds"], r["simulated"]) == ("end", "released", 1.0, True)
        v = calls(c)[0]
        assert (v["direction"], v["origin"], v["state"], v["codec"]) == ("out", "ptt", "TRANSMITTED", "codec2_3200")
        assert json.loads(ear.receive_text())["type"] == "start"                # the simulated station says it back
        n = 0
        while (m := ear.receive()).get("bytes"):
            n += 1
        assert n == 25 and json.loads(m["text"])["type"] == "end"
        wait_until(lambda: len(calls(c)) == 2, what="the answer's recording", timeout=5)
        assert gw.gate.tx_last_hour() == 1


@pytest.mark.parametrize("fault,why", [("stall", "stalled"), ("flood", "overrun"), ("inhibit", "gate:inhibited"), ("size", "bad_audio")])
def test_push_to_talk_ends_by_itself(ptt, fault, why):
    gw, app = ptt(sub="ptt" + fault)
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        ws.send_json({"type": "start", "dst": "@ALL"})
        assert ws.receive_json()["state"] == "on_air"
        ws.send_bytes(unit(0))
        if fault == "flood":
            for i in range(60):
                ws.send_bytes(unit(i))
        elif fault == "size":
            ws.send_bytes(b"xx")
        elif fault == "inhibit":
            assert c.post("/api/v1/radio/inhibit?on=true").status_code == 200
            for i in range(35):
                ws.send_bytes(unit(i))
                time.sleep(.04)
        r = ws.receive_json()
        assert r["why"] == why and gw.ptt.active is None and gw.backend.state == "connected"
        assert gw.db.scalar("SELECT COUNT(*) FROM voice WHERE state='QUEUED'") == 0


def test_push_to_talk_refusals(ptt, make_cfg):
    gw, app = ptt(sub="pttr")
    with TestClient(app) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        for body, code in (({"dst": ""}, "bad_callsign"), ({"dst": "@ALL", "codec": "imbe_4400"}, "codec_not_supported")):
            ws.send_json({"type": "start"} | body)
            assert ws.receive_json()["reason"] == code
        gw.backend.channel_fault = "unknown"
        ws.send_json({"type": "start", "dst": "@ALL"})
        assert ws.receive_json()["type"] == "refused"
        gw.backend.channel_fault = ""
        with c.websocket_connect("/api/v1/audio/ptt") as second:
            ws.send_json({"type": "start", "dst": "@ALL"})
            assert ws.receive_json()["state"] == "on_air"
            second.send_json({"type": "start", "dst": "@ALL"})
            assert second.receive_json()["reason"] == "busy"
        ws.close()
        wait_until(lambda: gw.ptt.active is None, what="the end of the abandoned call", timeout=5)
        assert gw.ptt.stats["disconnected"] == 1
    cfg = make_cfg("pttdm", radio={"backend": "dm32", "tx_enabled": True}, security={"auth_required": False})
    gw = Gateway(cfg, backend=Dm32SimBackend(cfg))
    with TestClient(create_app(gw, static_dir="/nonexistent")) as c, c.websocket_connect("/api/v1/audio/ptt") as ws:
        ws.send_json({"type": "start", "dst": "@ALL"})
        assert ws.receive_json()["reason"] == "live_voice_unavailable" and c.get("/api/v1/audio").json()["ptt"]["available"] is False


def test_the_audio_sockets_are_guarded(ptt):
    from conftest import tokens_for
    from starlette.websockets import WebSocketDisconnect
    gw, app = ptt(sub="pttauth", security={"auth_required": True})
    with TestClient(app) as c:
        view = {"Authorization": "Bearer " + tokens_for(gw).create("v", "viewer")}
        adm = {"Authorization": "Bearer " + tokens_for(gw).create("a", "admin")}
        for path, h in (("live", {}), ("ptt", {}), ("ptt", view), ("ptt", adm | {"Origin": "https://elsewhere.example"}), ("live", view | {"Origin": "https://elsewhere.example"})):
            with pytest.raises(WebSocketDisconnect), c.websocket_connect(f"/api/v1/audio/{path}", headers=h) as ws:
                ws.receive_json()
        with c.websocket_connect("/api/v1/audio/live", headers=view | {"Origin": "http://testserver"}):
            pass
