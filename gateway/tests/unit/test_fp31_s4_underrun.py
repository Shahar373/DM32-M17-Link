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


async def disarmed_and_held(r, m):
    await wait_for(lambda: not r.gw.gate.armed, timeout=20, what="disarmed")
    await wait_for(lambda: r.gw.messages.get(m["id"])["state"] != "TRANSMITTING", timeout=20, what="taken back")
    assert r.gw.db.scalar("SELECT held FROM messages WHERE id=?", (m["id"],)) == 1
    assert r.gw.messages.get(m["id"])["state"] == "QUEUED"


@pytest.mark.parametrize("clock_set_back", [False, True])
async def test_no_word_from_the_radio_then_not_armed(make_cfg, monkeypatch, clock_set_back):
    """The cable is cut while our call is on the air: no stream result at all, and the radio's next status says it is
    not armed. No word says why (S7's joint test with S3's radio)."""
    async with Rig(make_cfg, "cut", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        assert r.gw.arm_tx("test").allowed
        c, made = r.be.adapter.client, []
        stream, status = c.send_stream, c.get_status
        cut_until = [0.0]

        def get_status(*a, **k):
            if time.monotonic() < cut_until[0]:
                raise TimeoutError("the cable is cut")
            return status(*a, **k)

        def send_stream(*a, **k):
            n = stream(*a, **k)
            cut_until[0] = time.monotonic() + 2.0
            r.world.gateway_radio.armed = False
            made.append(r.gw.messages.create(FIELD, "waits", origin="web"))
            return n

        c.send_stream, c.get_status = send_stream, get_status
        ended, real = r.be._ended_unclean, time.time

        def then_the_clock_goes_back(why):
            ended(why)
            if clock_set_back:                          # a Pi without a clock chip that gets its time late
                monkeypatch.setattr(time, "time", lambda: real() - 7200)

        r.be._ended_unclean = then_the_clock_goes_back
        await send_from_telegram(r, 2)
        r.gw.voice._wake.set()
        await wait_for(lambda: made, timeout=20, what="on air")
        await disarmed_and_held(r, made[0])


async def test_a_packet_without_a_result_then_not_armed(make_cfg, monkeypatch):
    import asyncio

    import m17link_vgw.radio.dm32 as D
    async with Rig(make_cfg, "pkt", tx_enabled=True) as r:
        assert r.gw.arm_tx("test").allowed

        async def never(fut, timeout):
            await asyncio.sleep(1.0)                  # the radio has taken it over
            r.world.gateway_radio.armed = False
            raise asyncio.TimeoutError

        monkeypatch.setattr(D, "wait_within", never)
        first = r.gw.messages.create(FIELD, "no result", origin="web")
        await wait_for(lambda: not r.gw.gate.armed, timeout=20, what="disarmed")
        assert r.gw.messages.get(first["id"])["state"] != "QUEUED"           # it may have gone: never again by itself


async def test_an_expiry_without_a_call_of_ours_stays_as_it_was(make_cfg):
    async with Rig(make_cfg, "expiry", tx_enabled=True) as r:
        assert r.gw.arm_tx("test").allowed
        await wait_for(lambda: r.be.armed_effective()[0], timeout=20, what="radio armed")
        r.world.gateway_radio.armed = False
        await wait_for(lambda: not r.be.armed_effective()[0], timeout=20, what="radio not armed")
        import asyncio
        await asyncio.sleep(1.5)
        assert r.gw.gate.armed
