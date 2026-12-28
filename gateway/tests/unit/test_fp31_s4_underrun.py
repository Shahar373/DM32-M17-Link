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


KINDS = pytest.mark.parametrize("caps", [0, K.CAP_ROLE_AUTO], ids=["without-the-role", "with-the-role"])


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


@KINDS
@pytest.mark.parametrize("clock_set_back", [False, True])
async def test_no_word_from_the_radio_then_not_armed(make_cfg, monkeypatch, clock_set_back, caps):
    """The cable is cut while our call is on the air: no stream result at all, and the radio's next status says it is
    not armed. No word says why (S7's joint test with S3's radio)."""
    async with Rig(make_cfg, "cut", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200 | caps) as r:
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


@KINDS
async def test_a_packet_without_a_result_then_not_armed(make_cfg, monkeypatch, caps):
    import asyncio

    import m17link_vgw.radio.dm32 as D
    async with Rig(make_cfg, "pkt", tx_enabled=True, add_caps=caps) as r:
        assert r.gw.arm_tx("test").allowed

        async def never(fut, timeout):
            await asyncio.sleep(1.0)                  # the radio has taken it over
            r.world.gateway_radio.armed = False
            raise asyncio.TimeoutError

        monkeypatch.setattr(D, "wait_within", never)
        first = r.gw.messages.create(FIELD, "no result", origin="web")
        await wait_for(lambda: not r.gw.gate.armed, timeout=20, what="disarmed")
        assert r.gw.messages.get(first["id"])["state"] != "QUEUED"           # it may have gone: never again by itself


async def waiting_behind_a_call(r, result):
    """A voice message whose stream ends with ``result``, and a text that waits behind it; the radio stays armed."""
    assert r.gw.arm_tx("test").allowed

    def stream(seg):
        with r.be._lock:
            time.sleep(1.0)
        return len(seg.payloads), result

    r.be._send_segment = stream
    await send_from_telegram(r, 2)
    vid = r.gw.voice.list(direction="out")[0]["id"]
    r.gw.voice._wake.set()
    await wait_for(lambda: r.gw.voice.get(vid)["state"] == "TRANSMITTING", timeout=20, what="sending")
    m = r.gw.messages.create(FIELD, "waits", origin="web")
    await wait_for(lambda: r.gw.voice.get(vid)["state"] != "TRANSMITTING", timeout=20, what="the end")
    return m


@pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
@pytest.mark.parametrize("result", ["no stream result from the radio (TimeoutError)", K.TX_RESULTS[K.RESULT_NONE],
                                    K.TX_RESULTS[K.RESULT_ABORTED], K.TX_RESULTS[K.RESULT_RADIO_ENDED]])
async def test_a_call_without_a_result_on_a_radio_without_the_role(make_cfg, result):
    """S8-62: the operator's key ended the call, was up again at once, and the radio still says "armed"."""
    async with Rig(make_cfg, "none", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        m = await waiting_behind_a_call(r, result)
        asked = asked_spy(r.be.adapter)
        await disarmed_and_held(r, m)
        await wait_for(lambda: not r.world.gateway_radio.armed, timeout=20, what="the radio told")
        r.be.device_tx_ready()
        assert asked == []


@pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
@pytest.mark.parametrize("result", [K.TX_RESULTS[K.RESULT_ABORTED], K.TX_RESULTS[K.RESULT_RADIO_ENDED]])
async def test_a_result_from_a_radio_with_the_role_is_believed(make_cfg, result):
    """It takes the permission back itself, so with a result from it its "armed" is believed, as before."""
    async with Rig(make_cfg, "role", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200 | K.CAP_ROLE_AUTO) as r:
        m = await waiting_behind_a_call(r, result)
        await wait_for(lambda: r.gw.messages.get(m["id"])["state"] not in ("QUEUED", "TRANSMITTING"), timeout=20, what="sent")
        assert r.gw.gate.armed


@pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
@pytest.mark.parametrize("result", ["no stream result from the radio (TimeoutError)", K.TX_RESULTS[K.RESULT_NONE],
                                    "the radio did not answer before the stream (TimeoutError)"])
async def test_no_result_at_all_ends_the_permission_with_the_role_too(make_cfg, result):
    """S8-75: a short key at the end of a call or between two parts; such a radio remembers only a key that broke a
    call on the air. (For the last word one part must have gone: here the stream reports frames written.)"""
    async with Rig(make_cfg, "role-none", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200 | K.CAP_ROLE_AUTO) as r:
        m = await waiting_behind_a_call(r, result)
        asked = asked_spy(r.be.adapter)
        await disarmed_and_held(r, m)
        r.be.device_tx_ready()
        assert asked == []


@pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
@pytest.mark.parametrize("result", [K.TX_RESULTS[K.RESULT_SENT], K.TX_RESULTS[K.RESULT_MAX_TIME]])
async def test_a_result_from_the_radio_keeps_the_permission(make_cfg, result):
    async with Rig(make_cfg, "clean", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        m = await waiting_behind_a_call(r, result)
        await wait_for(lambda: r.gw.messages.get(m["id"])["state"] not in ("QUEUED", "TRANSMITTING"), timeout=20, what="sent")
        assert r.gw.gate.armed


async def test_a_packet_without_a_result_and_the_radio_still_armed(make_cfg, monkeypatch):
    import asyncio

    import m17link_vgw.radio.dm32 as D
    async with Rig(make_cfg, "pkt-armed", tx_enabled=True) as r:
        assert r.gw.arm_tx("test").allowed
        real, made = D.wait_within, []

        async def never(fut, timeout):
            if made:
                return await real(fut, timeout)
            await asyncio.sleep(1.0)
            made.append(r.gw.messages.create(FIELD, "waits", origin="web"))
            raise asyncio.TimeoutError

        monkeypatch.setattr(D, "wait_within", never)
        r.gw.messages.create(FIELD, "no result", origin="web")
        await wait_for(lambda: made and not r.gw.gate.armed, timeout=20, what="disarmed")
        await disarmed_and_held(r, made[0])


async def test_an_expiry_without_a_call_of_ours_stays_as_it_was(make_cfg):
    async with Rig(make_cfg, "expiry", tx_enabled=True) as r:
        assert r.gw.arm_tx("test").allowed
        await wait_for(lambda: r.be.armed_effective()[0], timeout=20, what="radio armed")
        r.world.gateway_radio.armed = False
        await wait_for(lambda: not r.be.armed_effective()[0], timeout=20, what="radio not armed")
        import asyncio
        await asyncio.sleep(1.5)
        assert r.gw.gate.armed


async def test_nothing_is_written_on_a_status_older_than_the_unclean_end(make_cfg):
    """S8-72: until the radio has answered again, its last "armed" says nothing about now."""
    async with Rig(make_cfg, "older", tx_enabled=True, add_caps=K.CAP_ROLE_AUTO) as r:
        assert r.gw.arm_tx("test").allowed
        await wait_for(lambda: r.be.armed_effective()[0], timeout=20, what="radio armed")
        with r.be._lock:                                     # no new status can arrive meanwhile
            r.be._ended_unclean("a test")
            ok, why = r.be.armed_effective()
            assert not ok and "did not end cleanly" in why
        await wait_for(lambda: r.be.armed_effective()[0], timeout=20, what="the next status")
