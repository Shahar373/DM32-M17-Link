# SPDX-License-Identifier: MIT
"""[REAL Gateway code, read only] Deterministic reproduction of the acknowledgement race (FP3.1, S7 request 001).

The cause, without any load or timing: ``spy`` notes an answer when its transmission STARTS. ``AckResponder`` keeps the answer
pending until the transmission has ENDED, and joins a second copy of the text with a pending answer (``coalesced``, by design).
A test that sends the second copy on "the spy saw an ack" therefore sometimes gets one answer and waits forever for the second.
Here the first transmission is held open on an event, so the window is always there. SYNTHETIC; no hardware, no RF."""
import asyncio

from .test_gateway_vgw_real import GW, ST, Gateway, burst, cfg, hear, until  # noqa: F401  (skips without the real Gateway)


def held_spy(gw):
    """Like ``spy``, but the first answer stays "on the air" until ``release`` is set."""
    frames, release = [], asyncio.Event()
    orig = gw.backend.transmit

    async def tx(frame):
        frames.append(frame)
        if frame.kind == "ack" and sum(x.kind == "ack" for x in frames) == 1:
            await release.wait()
        return await orig(frame)
    gw.backend.transmit = tx
    return frames, release


def acks(frames):
    return [x.payload[0] for x in frames if x.kind == "ack"]


def two_copies():
    t = burst(ST, GW, "text", text="twice", wire_id=0x4343)
    return [f for _, f in hear([t, t])]


def run(tmp_path, body):
    first, second = two_copies()

    async def go():
        gw = Gateway(cfg(tmp_path))
        await gw.start()
        try:
            frames, release = held_spy(gw)
            await gw._dispatch(first)
            await until(lambda: acks(frames) == [0])                # the old wait condition: true from the START of the answer
            return await body(gw, frames, release, second)
        finally:
            release.set()
            await gw.stop()
    return asyncio.run(go())


def test_a_copy_that_arrives_while_the_answer_is_on_air_is_joined_with_it(tmp_path):
    async def body(gw, frames, release, second):
        counters = gw.reliable.responder.counters
        assert counters["sent"] == 0                                # the spy saw it; the Gateway has not counted it as sent
        await gw._dispatch(second)
        assert counters["coalesced"] == 1 and counters["scheduled"] == 1
        release.set()
        await until(lambda: counters["sent"] == 1)
        assert not gw.reliable.responder._pending and acks(frames) == [0]   # no second answer will ever come
    run(tmp_path, body)


def test_a_copy_sent_after_the_answer_is_counted_is_answered_again(tmp_path):
    """The condition the fixed tests use. It holds however long the first transmission takes."""
    async def body(gw, frames, release, second):
        counters = gw.reliable.responder.counters
        release.set()
        await until(lambda: counters["sent"] == 1)
        await gw._dispatch(second)
        await until(lambda: counters["sent"] == 2)
        assert counters["coalesced"] == 0 and acks(frames) == [0, 1]       # ok, then duplicate
    run(tmp_path, body)
