# SPDX-License-Identifier: MIT
"""S7-9. The radio gives no answer just before a call would start: nothing goes on the air, not later either, and the page says why.
SIMULATION, one process: the silence is at exactly that question, whatever the speed of the computer."""
from __future__ import annotations

import asyncio

import pytest
from test_dm32_voice_link import Rig
from test_dm32_voice_tx import send_from_telegram
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link_vgw.audio import Codec


@pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
async def test_no_call_starts_when_the_radio_is_silent_just_before_it(make_cfg):
    async with Rig(make_cfg, "silent", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        assert r.gw.arm_tx("test").allowed
        c, real, streams, silent = r.be.adapter.client, r.be._send_segment, [], [True]
        status, stream = c.get_status, c.send_stream
        c.send_stream = lambda *a, **k: (streams.append(1), stream(*a, **k))[1]

        def no_answer(*a, **k):
            raise TimeoutError("no answer")

        def segment(seg):
            c.get_status = no_answer if silent[0] else status
            try:
                return real(seg)
            finally:
                c.get_status = status

        r.be._send_segment = segment
        await send_from_telegram(r, 2)
        vid = r.gw.voice.list(direction="out")[0]["id"]
        r.gw.voice._wake.set()
        v = await wait_for(lambda: (x := r.gw.voice.get(vid))["state"] not in ("QUEUED", "CONVERTING", "TRANSMITTING") and x, timeout=20, what="the end")
        assert v["state"] == "FAILED" and "did not answer before the stream" in v["error"] and "not resent" in v["error"], v
        assert streams == []
        silent[0] = False
        r.gw.voice._wake.set()
        await asyncio.sleep(3)
        assert streams == [] and r.gw.voice.get(vid)["state"] == "FAILED"          # the radio answers again; the call still does not go out
        if not r.gw.gate.armed:
            assert r.gw.arm_tx("test").allowed
        r.gw.voice.retry(vid, "test")                                              # a person may
        r.gw.voice._wake.set()
        await wait_for(lambda: r.gw.voice.get(vid)["state"] == "TRANSMITTED", timeout=20, what="sent again by a person")
        assert streams == [1]
