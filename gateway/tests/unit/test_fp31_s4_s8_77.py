# SPDX-License-Identifier: MIT
"""SIMULATION. A result of the radio counts for a transmission only when the radio's number for it moved by exactly one
(S8-77): a radio that missed one, a short key or a damaged frame, still says "sent" about the one before."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_dm32_voice_link import FIELD, Rig
from test_dm32_voice_tx import send_from_telegram
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link_vgw.audio import Codec
from m17link_vgw.radio.dm32 import Dm32SerialBackend

VOICE = pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")


async def one_call(r) -> dict:
    """A voice message to its end."""
    before = {v["id"] for v in r.gw.voice.list(direction="out")}
    await send_from_telegram(r, 2)
    vid = next(v["id"] for v in r.gw.voice.list(direction="out") if v["id"] not in before)
    r.gw.voice._wake.set()
    await wait_for(lambda: r.gw.voice.get(vid)["state"] not in ("PENDING", "QUEUED", "TRANSMITTING", "CONVERTING"), timeout=30, what="the end")
    return r.gw.voice.get(vid)


def radio(r):
    return r.world.gateway_radio.c


def not_taken(r, then=None):
    """The next streams are written, and the radio takes none of them."""
    def send_stream(lsf, payloads, *a, **k):
        if then:
            then()
        return len(payloads)

    r.be.adapter.client.send_stream = send_stream


async def held_and_disarmed(r, m):
    await wait_for(lambda: not r.gw.gate.armed, timeout=20, what="disarmed")
    await wait_for(lambda: r.gw.messages.get(m["id"])["state"] == "QUEUED", timeout=20, what="taken back")
    assert r.gw.db.scalar("SELECT held FROM messages WHERE id=?", (m["id"],)) == 1


@VOICE
@pytest.mark.parametrize("caps", [0, K.CAP_ROLE_AUTO], ids=["without-the-role", "with-the-role"])
@pytest.mark.parametrize("what", ["not-taken", "another-since", "restarted"])
async def test_the_result_of_the_stream_before_is_not_this_streams(make_cfg, what, caps):
    async with Rig(make_cfg, "old", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200 | caps) as r:
        assert r.gw.arm_tx("test").allowed
        assert (await one_call(r))["state"] == "TRANSMITTED"
        assert radio(r).stream_result == K.RESULT_SENT                     # what the status goes on saying
        made = []

        def meanwhile():
            made.append(r.gw.messages.create(FIELD, "waits", origin="web"))
            if what == "another-since":
                radio(r).stream_id = (radio(r).stream_id + 2) & 0xFF
            elif what == "restarted":
                radio(r).stream_id, radio(r).stream_result = 0, K.RESULT_NONE

        not_taken(r, meanwhile)
        v = await one_call(r)
        assert v["state"] not in ("TRANSMITTED", "QUEUED"), v                # never "sent", never again by itself
        await held_and_disarmed(r, made[0])


@VOICE
async def test_the_number_wraps_at_256(make_cfg):
    async with Rig(make_cfg, "wrap", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        assert r.gw.arm_tx("test").allowed
        radio(r).stream_id = 255
        assert (await one_call(r))["state"] == "TRANSMITTED" and radio(r).stream_id == 0
        assert r.gw.gate.armed


@VOICE
async def test_a_status_without_the_number_gives_no_result(make_cfg):
    async with Rig(make_cfg, "nonum", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        assert r.gw.arm_tx("test").allowed
        c = r.be.adapter.client
        real = c.get_status
        c.get_status = lambda *a, **k: {x: y for x, y in real(*a, **k).items() if x != "stream_id"}
        assert (await one_call(r))["state"] != "TRANSMITTED"
        await wait_for(lambda: not r.gw.gate.armed, timeout=20, what="disarmed")


@VOICE
async def test_the_rest_of_a_long_message_is_not_sent_after_a_part_that_was_not_taken(make_cfg):
    async with Rig(make_cfg, "parts", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        r.be.adapter.info.max_tx_seconds = 1
        assert r.gw.arm_tx("test").allowed
        c, streams = r.be.adapter.client, []
        real = c.send_stream

        def send_stream(lsf, payloads, *a, **k):
            streams.append(len(payloads))
            return len(payloads) if len(streams) == 2 else real(lsf, payloads, *a, **k)

        c.send_stream = send_stream
        v = await one_call(r)
        assert len(streams) == 2 and v["state"] not in ("TRANSMITTED", "QUEUED"), (streams, v)


async def test_the_result_of_the_packet_before_is_not_this_packets(make_cfg):
    async with Rig(make_cfg, "pkt-old", tx_enabled=True) as r:
        assert r.gw.arm_tx("test").allowed

        def state(m):
            return r.gw.messages.get(m["id"])["state"]

        first = r.gw.messages.create(FIELD, "goes", origin="web")
        await wait_for(lambda: state(first) in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=20, what="sent")
        made = []

        def lost(*a, **k):                               # the packet does not arrive whole, and something else keys meanwhile
            radio(r).tx_bursts += 1
            made.append(r.gw.messages.create(FIELD, "waits", origin="web"))

        r.be.adapter.client.send_full_packet = lost
        m = r.gw.messages.create(FIELD, "never arrives", origin="web")
        await wait_for(lambda: made, timeout=20, what="written")
        await wait_for(lambda: state(m) not in ("QUEUED", "TRANSMITTING"), timeout=30, what="the end")
        assert state(m) not in ("TRANSMITTED", "ACKNOWLEDGED"), r.gw.messages.get(m["id"])
        await held_and_disarmed(r, made[0])


@pytest.mark.parametrize("by", [2, 40], ids=["by-two", "by-many"])
async def test_a_packet_number_that_moved_by_more_than_one_is_not_this_packets(make_cfg, by):
    async with Rig(make_cfg, f"pkt-{by}", tx_enabled=True) as r:
        assert r.gw.arm_tx("test").allowed

        def state(m):
            return r.gw.messages.get(m["id"])["state"]

        first = r.gw.messages.create(FIELD, "goes", origin="web")
        await wait_for(lambda: state(first) in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=20, what="sent")

        def lost(*a, **k):                               # the radio took others meanwhile, and says "sent" about the last of them
            radio(r).packet_id = (radio(r).packet_id + by) & 0xFF
            radio(r).tx_bursts += by

        r.be.adapter.client.send_full_packet = lost
        m = r.gw.messages.create(FIELD, "never arrives", origin="web")
        await wait_for(lambda: state(m) not in ("QUEUED", "TRANSMITTING"), timeout=30, what="the end")
        assert state(m) not in ("TRANSMITTED", "ACKNOWLEDGED"), r.gw.messages.get(m["id"])


@pytest.mark.parametrize("number", [7, None], ids=["numbered", "without-numbers"])
def test_after_a_stop_a_counted_burst_is_not_the_packet_while_its_number_stands(number):
    base = {"packet_id": number, "tx_bursts": 3}
    m = SimpleNamespace(mono=lambda: 10.0, _inflight=SimpleNamespace(local=1), _inflight_t0=9.0, _inflight_air=.1,
                        _inflight_base=base, handed_packet=None)
    a = SimpleNamespace(m=m, info=SimpleNamespace(capabilities=0))
    said = Dm32SerialBackend._packet_after_stop(None, a, {"packet_id": number, "tx_bursts": 4, "packet_result_code": 1})
    assert (said[0] == "none") is (number is not None)        # without numbers the counter is all there is
