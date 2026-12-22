# SPDX-License-Identifier: MIT
"""FP2.1: DM32 voice at Codec 2 1600 in both directions, and a voice transmission cut by the cable (SIMULATION: virtual
radio, mock Telegram; no serial port, no RF)."""
from __future__ import annotations

import asyncio

import pytest
from test_dm32_voice_link import FIELD, Rig
from test_dm32_voice_tx import field_receiver, send_from_telegram
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link_vgw.audio import Codec

pytestmark = pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
CAPS = K.CAP_VOICE_3200 | K.CAP_VOICE_1600


async def test_field_voice_1600_reaches_telegram_as_ogg(make_cfg):
    async with Rig(make_cfg, "r16") as r:
        r.speak(2.0, 1600)
        v = await wait_for(lambda: (r.gw.voice.list(direction="in") or [None])[0], timeout=12, what="voice message")
        assert v["codec_mode"] == 1600 and abs(v["duration_s"] - 2.0) <= 0.1 and v["loss"]["tail_unknown"] is False
        assert r.gw.voice.ogg_bytes(v["id"])[:4] == b"OggS"
        assert len(await r.tg_voices()) == 1


async def test_telegram_voice_is_sent_at_1600_and_terminated(make_cfg):
    async with Rig(make_cfg, "t16", voice_tx=True, tx_enabled=True, add_caps=CAPS) as r:
        r.cfg.voice.codec_mode = 1600
        rx, got = field_receiver(r)
        assert r.gw.arm_tx("test").allowed
        await send_from_telegram(r, 3)
        r.gw.voice._wake.set()
        v = await wait_for(lambda: (x := r.gw.voice.list(direction="out")[0])["state"] in ("TRANSMITTED", "FAILED")
                           and x, timeout=30, what="voice sent")
        assert v["state"] == "TRANSMITTED" and v["codec_mode"] == 1600, v["error"]
        await wait_for(lambda: got, timeout=6, what="field receiver stream")
        assert got[0].voice_mode == 1600 and got[0].voice_rx["eos_seen"]


async def test_voice_cut_by_the_cable_is_unknown_and_never_resent(make_cfg):
    async with Rig(make_cfg, "cut", voice_tx=True, tx_enabled=True, add_caps=CAPS) as r:
        assert r.gw.arm_tx("test").allowed
        calls = []
        real = r.be._send_segment

        def send_then_pull(seg):
            calls.append(seg.index)
            n, word = real(seg)
            r.world.unplug_gateway(True)                     # pulled while the second segment is still to go
            return n, word
        r.be._send_segment = send_then_pull
        await send_from_telegram(r, 12)
        vid = r.gw.voice.list(direction="out")[0]["id"]
        r.gw.voice._wake.set()
        await wait_for(lambda: r.gw.voice.get(vid)["state"] == "DELIVERY_UNKNOWN", timeout=40,
                       what="DELIVERY_UNKNOWN")
        r.world.unplug_gateway(False)
        await wait_for(lambda: r.be.state == "connected", timeout=40, what="reconnected")
        r.gw.arm_tx("test")
        await asyncio.sleep(3.0)
        assert calls in ([0], [0, 1]) and r.gw.voice.get(vid)["state"] == "DELIVERY_UNKNOWN"   # no segment sent twice
