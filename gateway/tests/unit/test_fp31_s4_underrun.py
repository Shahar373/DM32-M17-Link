# SPDX-License-Identifier: MIT
"""SIMULATION. A stream the radio ended with UNDERRUN ends the permission to send (S8-01), as an HD LIVE call that was
too late does (tests/integration/test_fp31_s4_radio_ended.py)."""
from __future__ import annotations

import time

import pytest
from test_dm32_voice_link import FIELD, Rig
from test_dm32_voice_tx import send_from_telegram
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link_vgw.audio import Codec


def asked_spy(adapter):
    asked, real = [], adapter.request_arm
    adapter.request_arm = lambda: (asked.append(time.monotonic()), real())[1]
    return asked


@pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
async def test_stream_underrun(make_cfg):
    async with Rig(make_cfg, "under", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        assert r.gw.arm_tx("test").allowed

        def late(seg):
            with r.be._lock:                     # as the real one: the line is ours while the stream is written
                time.sleep(1.0)
            return len(seg.payloads), K.TX_RESULTS[K.RESULT_UNDERRUN]

        r.be._send_segment = late
        await send_from_telegram(r, 2)
        vid = r.gw.voice.list(direction="out")[0]["id"]
        r.gw.voice._wake.set()
        await wait_for(lambda: r.gw.voice.get(vid)["state"] == "TRANSMITTING", timeout=20, what="sending")
        m = r.gw.messages.create(FIELD, "waits", origin="web")
        asked = asked_spy(r.be.adapter)
        await wait_for(lambda: r.gw.voice.get(vid)["state"] != "TRANSMITTING", timeout=20, what="the end")
        assert not r.gw.gate.armed
        assert r.gw.voice.get(vid)["state"] != "QUEUED"                      # never again by itself
        await wait_for(lambda: r.gw.messages.get(m["id"])["state"] != "TRANSMITTING", timeout=20, what="taken back")
        assert r.gw.db.scalar("SELECT held FROM messages WHERE id=?", (m["id"],)) == 1
        assert r.gw.messages.get(m["id"])["state"] == "QUEUED"
        r.be.device_tx_ready()
        assert asked == []
        assert r.gw.arm_tx("test").allowed                                   # the operator decides; what waited stays held
        assert r.gw.db.scalar("SELECT held FROM messages WHERE id=?", (m["id"],)) == 1
