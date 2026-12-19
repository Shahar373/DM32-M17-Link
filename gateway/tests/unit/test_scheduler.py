# SPDX-License-Identifier: MIT
"""The half-duplex radio scheduler (m17link_vgw.radio.scheduler), the only path to ``backend.transmit``.

Covers: transmissions never overlap; the gate is checked at key-up (a gate closed after queueing gives TxRefused and
no transmission); too-long and duplicate jobs are rejected; waiting for a busy channel, then a timeout; cancelling a
queued job; failed transmissions are returned to the owner, never retried by the scheduler; priorities; airtime
estimates; stop() rejects what is still queued.
"""
from __future__ import annotations

import asyncio

import pytest
from vgw_fakes import FakeRadio

from m17link_vgw.events import EventBus
from m17link_vgw.radio.base import TxFrame
from m17link_vgw.radio.scheduler import RadioScheduler, TxRefused, TxRejected, packet_airtime, voice_airtime
from m17link_vgw.radio.txgate import TxGate


def make(backend=None, *, physical=False, tx_enabled=True, gap=0.0, busy_timeout=0.3, max_tx=10.5, max_voice=31.0,
         per_hour=1000):
    be = backend or FakeRadio(physical=physical)
    g = TxGate(be.physical, tx_enabled, 600, per_hour)
    bus = EventBus()
    s = RadioScheduler(be, g, bus, max_tx_seconds=max_tx, max_voice_seconds=max_voice, min_gap_s=gap,
                       channel_clear_timeout_s=busy_timeout)
    return s, be, g, bus


def text(ref: str, t: str = "hello", dst: str = "4X1ABC") -> TxFrame:
    return TxFrame("text", "GW1TST", dst, text=t, ref=ref)


async def test_transmissions_never_overlap():
    be = FakeRadio(tx_time=0.03)
    s, be, g, _ = make(be, gap=0.01)
    s.start()
    futs = [s.submit(text(f"m{i}")) for i in range(6)]
    res = await asyncio.gather(*futs)
    await s.stop()
    assert all(r.ok for r in res)
    assert be.max_active == 1
    tx = sorted(be.transmissions, key=lambda t: t["start"])
    assert len(tx) == 6
    for a, b in zip(tx, tx[1:]):
        assert b["start"] >= a["end"] + 0.01 - 1e-3            # no overlap, and the minimum gap holds
    assert s.stats["transmitted"] == 6 and s.stats["submitted"] == 6


async def test_gate_is_checked_at_key_up_not_at_submit():
    s, be, g, _ = make(physical=True)
    assert g.arm("op").allowed
    s.start()
    fut = s.submit(text("m1"))                  # accepted while armed
    g.disarm()                                  # the gate closes before the worker keys up
    with pytest.raises(TxRefused) as ei:
        await fut
    assert ei.value.decision.reason == "not_armed"
    assert be.transmissions == []
    assert s.stats["refused"] == 1
    await s.stop()


async def test_refused_when_tx_disabled_even_if_submitted():
    s, be, g, _ = make(physical=True, tx_enabled=False)
    s.start()
    with pytest.raises(TxRefused) as ei:
        await s.submit(text("m1"))
    assert ei.value.decision.reason == "tx_disabled"
    assert be.transmissions == []
    await s.stop()


async def test_device_not_ready_refuses_at_key_up():
    be = FakeRadio(physical=True)
    be.ready = (False, "operator has not allowed Host TX")
    s, be, g, _ = make(be)
    g.arm("op")
    s.start()
    with pytest.raises(TxRefused) as ei:
        await s.submit(text("m1"))
    assert ei.value.decision.reason == "device_not_ready"
    assert be.transmissions == []
    await s.stop()


async def test_too_long_rejected():
    s, be, g, _ = make(max_tx=0.5)
    s.start()
    with pytest.raises(TxRejected) as ei:
        await s.submit(text("long", "x" * 300))          # (300+2+26)//25 + 3 = 16 frames = 0.64 s
    assert ei.value.code == "too_long"
    voice = TxFrame("voice", "GW1TST", "4X1ABC", voice_frames=b"\x00" * 16 * 800, voice_mode=3200, ref="v")
    s2, be2, _, _ = make(max_voice=31.0)
    s2.start()
    with pytest.raises(TxRejected) as ei2:
        await s2.submit(voice)                           # 803 frames = 32.1 s > 31 s
    assert ei2.value.code == "too_long"
    assert be.transmissions == [] and be2.transmissions == []
    await s.stop()
    await s2.stop()


async def test_duplicate_ref_rejected_while_queued():
    be = FakeRadio(tx_time=0.05)
    s, be, g, _ = make(be)
    s.start()
    f1 = s.submit(text("same"))
    f2 = s.submit(text("same"))
    with pytest.raises(TxRejected) as ei:
        await f2
    assert ei.value.code == "duplicate"
    assert (await f1).ok
    assert be.refs == ["same"]
    r3 = await s.submit(text("same"))                    # once done, the ref may be used again (owner's retry)
    assert r3.ok
    await s.stop()


async def test_busy_channel_wait_then_transmit():
    be = FakeRadio()
    loop = asyncio.get_running_loop()
    clear_at = loop.time() + 0.25
    be.busy_fn = lambda: loop.time() < clear_at
    s, be, g, _ = make(be, busy_timeout=2.0)
    s.start()
    r = await s.submit(text("m1"))
    assert r.ok
    assert be.transmissions[0]["start"] >= clear_at - 0.01
    assert s.stats["busy_waits"] == 1 and s.stats["busy_timeouts"] == 0
    await s.stop()


async def test_busy_channel_timeout():
    be = FakeRadio()
    be.busy = True
    s, be, g, _ = make(be, busy_timeout=0.3)
    s.start()
    with pytest.raises(TxRejected) as ei:
        await s.submit(text("m1"))
    assert ei.value.code == "channel_busy"
    assert be.transmissions == []
    assert s.stats["busy_timeouts"] == 1
    await s.stop()


async def test_cancel_queued_job():
    be = FakeRadio(tx_time=0.1)
    s, be, g, _ = make(be)
    s.start()
    f1 = s.submit(text("a"))
    f2 = s.submit(text("b"))
    await asyncio.sleep(0.02)                            # "a" is on air
    assert s.cancel("a") is False                        # on air: cannot be cancelled
    assert s.cancel("b") is True
    with pytest.raises(TxRejected) as ei:
        await f2
    assert ei.value.code == "cancelled"
    assert (await f1).ok
    await asyncio.sleep(0.05)
    assert be.refs == ["a"]
    assert s.cancel("nope") is False
    await s.stop()


async def test_failure_is_not_retried_by_the_scheduler():
    be = FakeRadio()
    be.result_ok = False
    s, be, g, _ = make(be)
    s.start()
    r = await s.submit(text("m1"))
    assert r.ok is False
    await asyncio.sleep(0.1)
    assert be.refs == ["m1"]
    assert s.stats["failed"] == 1
    be.raise_on_tx = RuntimeError("driver exploded")
    r2 = await s.submit(text("m2"))
    assert r2.ok is False and "backend error" in r2.detail
    await asyncio.sleep(0.1)
    assert be.refs == ["m1", "m2"]
    assert be.counters["tx_failed"] == 2
    await s.stop()


async def test_priority_order():
    be = FakeRadio(tx_time=0.05)
    s, be, g, _ = make(be)
    s.start()
    first = s.submit(text("first"), prio=5)
    await asyncio.sleep(0.01)                            # "first" is on air
    fs = [s.submit(text("voice-ish"), prio=7), s.submit(text("msg"), prio=5), s.submit(text("test"), prio=0)]
    await asyncio.gather(first, *fs)
    assert be.refs == ["first", "test", "msg", "voice-ish"]
    await s.stop()


async def test_submit_when_stopped_and_stop_rejects_queue():
    s, be, g, _ = make()
    with pytest.raises(TxRejected) as ei:
        await s.submit(text("m"))
    assert ei.value.code == "stopped"
    be2 = FakeRadio(tx_time=0.2)
    s2, be2, _, _ = make(be2)
    s2.start()
    s2.submit(text("a"))
    f = s2.submit(text("b"))
    await asyncio.sleep(0.02)
    await s2.stop()
    with pytest.raises(TxRejected) as ei2:
        await f
    assert ei2.value.code == "stopped"
    assert "b" not in be2.refs


async def test_events_and_airtime():
    s, be, g, bus = make()
    sub = bus.subscribe()
    s.start()
    f = text("m1", "שלום")
    r = await s.submit(f)
    assert r.ok
    assert f.airtime_s == pytest.approx(packet_airtime(len("שלום".encode()) + 2))
    phases = []
    while not sub.q.empty():
        ev = sub.q.get_nowait()
        if ev.type == "radio.tx":
            phases.append(ev.data["phase"])
    assert phases == ["start", "end"]
    assert voice_airtime(50) == pytest.approx(53 * 0.04)
    await s.stop()


def test_radio_not_connected_is_a_wait_reason():
    """A radio that is reconnecting or unavailable makes the scheduler wait (no attempt is spent on a dead link)."""
    s, be, g, _ = make()
    for st in ("reconnecting", "unavailable", "connecting", "error", "stopped"):
        be.state = st
        d = s.check()
        assert not d.allowed and d.reason == "radio_unavailable", st
    be.state = "connected"
    assert s.check().allowed
    # the gate's own reasons come first: an inhibit is reported as such even while the radio is down
    g.set_inhibit(True)
    be.state = "reconnecting"
    assert s.check().reason == "inhibited"
