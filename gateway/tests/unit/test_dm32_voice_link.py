# SPDX-License-Identifier: MIT
"""Path A through the real Dm32SerialBackend, the SDK client and the SDK's virtual radio (SIMULATION; no serial port, no
radio, no RF, no real Telegram). The field handheld "speaks" a voice stream on the simulated air; the Gateway DM32 forwards it
as KISS port 2 frames; the backend turns it into one voice message, which the mock Telegram receives once.

Also: off by default, unsupported firmware, text and GPS during a call, the line discipline kept, a cable disconnect."""
from __future__ import annotations

import asyncio

import pytest
from dm32_voice_sim import call_frames
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link_vgw.audio import Codec
from m17link_vgw.telegram.transport import MockTransport

pytestmark = pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
pytest.importorskip("m17link_sdr.voice")
FIELD = "4X1ABC"


class Rig:
    def __init__(self, make_cfg, sub, voice_rx=True, drop_caps=0, add_caps=0, voice_tx=False, tx_enabled=False):
        from m17link.peer_sim import PeerTransport
        from m17link_gateway.simworld import SimWorld

        from m17link_vgw.core.gateway import Gateway
        from m17link_vgw.radio.dm32 import Dm32SerialBackend
        self.cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": tx_enabled, "dm32": {"voice_rx": voice_rx, "voice_tx": voice_tx}},
                            voice={"engine": "dv"},
                            telegram={"enabled": True, "mode": "mock", "allowed_users": [1, 1001],
                                      "routes": [{"chat_id": 7, "station": FIELD}]})
        self.world = SimWorld("GW1TST", [FIELD], seed=3, gateway_operator_auto=True, gateway_radio={"report_channel": True})
        if drop_caps or add_caps:
            r, base = self.world.gateway_radio, self.world.gateway_radio._caps
            r._caps = lambda: (base() & ~drop_caps) | add_caps
        self.be = Dm32SerialBackend(self.cfg, transport_factory=lambda: PeerTransport(self.world.gateway_radio),
                                    describe="peer_sim", device_simulated=True)
        self.api = MockTransport()
        self.gw = Gateway(self.cfg, backend=self.be, telegram_transport=self.api)

    async def __aenter__(self):
        async def ticker():
            while True:
                self.world.tick()
                await asyncio.sleep(0.02)
        self._tick = asyncio.create_task(ticker())
        await self.gw.start()
        await wait_for(lambda: self.be.state == "connected", timeout=10, what="DM32 connected")
        return self

    async def __aexit__(self, *a):
        self._tick.cancel()
        await self.gw.stop()
        self.world.close()

    def speak(self, seconds, mode=3200):
        codec, evs = call_frames(seconds, mode)
        self.world.station(FIELD).radio.air_stream("@ALL", [e.frame.payload for e in evs[1:]], data_type=2 if mode == 3200 else 3)

    async def tg_voices(self, timeout=10.0):
        """Flush the Telegram outbox until the voice note shows up (the forward hook runs on a worker thread: not instant on a slow runner),
        then once more so a duplicate would show too."""
        import time
        end = time.monotonic() + timeout
        while time.monotonic() < end and not self.api.to(7, "sendVoice"):
            await self.gw.telegram.flush()
            await asyncio.sleep(0.1)
        for _ in range(3):
            await self.gw.telegram.flush()
            await asyncio.sleep(0.1)
        return self.api.to(7, "sendVoice")


async def test_field_voice_reaches_telegram_once_with_source_and_no_loss(make_cfg):
    async with Rig(make_cfg, "a1") as r:
        assert r.be.capabilities().rx_voice and r.be.capabilities().voice_modes == (3200, 1600)
        r.speak(2.0)
        v = await wait_for(lambda: (r.gw.voice.list(direction="in") or [None])[0], timeout=12, what="voice message")
        assert v["station_id"] == FIELD and abs(v["duration_s"] - 2.0) <= 0.1 and v["has_audio"]
        assert v["loss"]["measured_frames"] == 0 and v["loss"]["tail_unknown"] is False
        assert len(await r.tg_voices()) == 1
        assert len(r.gw.voice.list(direction="in")) == 1
        assert r.be.watch.counters["writes_while_radio_sending"] == 0
        assert r.be.health()["voice"]["rx"]["counters"]["delivered"] == 1


async def test_voice_is_off_by_default_and_the_stream_is_only_counted(make_cfg):
    async with Rig(make_cfg, "a2", voice_rx=False) as r:
        assert not r.be.capabilities().rx_voice
        r.speak(1.0)
        await wait_for(lambda: r.be.voice_rx_ignored["disabled"] > 10, timeout=8, what="stream seen and ignored")
        assert r.gw.voice.list(direction="in") == [] and r.be.health()["voice"]["rx"]["ready"] is False


async def test_firmware_without_rx_stream_falls_back_visibly(make_cfg):
    async with Rig(make_cfg, "a3", drop_caps=K.CAP_RX_STREAM) as r:
        assert not r.be.capabilities().rx_voice
        ok, why = r.be.voice_rx_ready()
        assert not ok and "RX_STREAM" in why
        r.speak(1.0)
        await wait_for(lambda: r.be.voice_rx_ignored["unsupported_firmware"] > 10, timeout=8, what="ignored")
        assert r.gw.voice.list(direction="in") == []


async def test_text_and_gps_during_and_after_a_call_are_not_disturbed(make_cfg):
    async with Rig(make_cfg, "a4") as r:
        st = r.world.station(FIELD)
        r.speak(2.0)
        await asyncio.sleep(0.5)
        st.send("GW1TST", "מגיע בעוד חמש דקות", receipt=False)
        st.send_location(31.8969, 35.0095)
        v = await wait_for(lambda: (r.gw.voice.list(direction="in") or [None])[0], timeout=15, what="voice message")
        m = await wait_for(lambda: (r.gw.messages.list(direction="in") or [None])[0], timeout=15, what="text message")
        assert m["text"] == "מגיע בעוד חמש דקות" and v["loss"]["measured_frames"] == 0
        assert r.be.watch.counters["writes_while_radio_sending"] == 0
        assert len(r.gw.voice.list(direction="in")) == 1


async def test_cable_disconnect_during_a_stream_delivers_incomplete_and_the_gateway_recovers(make_cfg):
    async with Rig(make_cfg, "a5") as r:
        r.speak(6.0)
        await wait_for(lambda: r.be.voice_rx.open(), timeout=8, what="stream open")
        await asyncio.sleep(1.0)
        r.world.unplug_gateway(True)
        v = await wait_for(lambda: (r.gw.voice.list(direction="in") or [None])[0], timeout=15, what="incomplete voice message")
        assert v["loss"]["tail_unknown"] is True and 0.5 < v["duration_s"] < 5.0
        r.world.unplug_gateway(False)
        await wait_for(lambda: r.be.state == "connected", timeout=40, what="reconnected")
        r.speak(1.0)
        await wait_for(lambda: len(r.gw.voice.list(direction="in")) == 2, timeout=15, what="second call after reconnect")
