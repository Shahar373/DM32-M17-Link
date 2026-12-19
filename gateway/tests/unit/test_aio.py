# SPDX-License-Identifier: MIT
"""Cancellation-safe waiting (m17link_vgw/aio.py). On Python 3.11, asyncio.wait_for could swallow a cancellation,
and Gateway.stop() then waited forever (found by CI on 3.11, the Python of Raspberry Pi OS 12)."""
from __future__ import annotations

import asyncio
import time

import pytest

from m17link_vgw.aio import stop_task, wait_event, wait_within


async def test_wait_event():
    ev = asyncio.Event()
    t0 = time.monotonic()
    assert await wait_event(ev, 0.05) is False and time.monotonic() - t0 < 1
    asyncio.get_running_loop().call_later(0.02, ev.set)
    assert await wait_event(ev, 5) is True
    assert len([t for t in asyncio.all_tasks() if t is not asyncio.current_task()]) == 0   # nothing left behind


async def test_wait_within_timeout_and_result():
    assert await wait_within(asyncio.sleep(0, "x"), 1) == "x"
    slow = asyncio.ensure_future(asyncio.sleep(10))
    with pytest.raises(asyncio.TimeoutError):
        await wait_within(slow, 0.02)
    await asyncio.sleep(0)
    assert slow.cancelled()
    keep = asyncio.ensure_future(asyncio.sleep(0.05, "done"))
    with pytest.raises(asyncio.TimeoutError):
        await wait_within(keep, 0.01, cancel_on_timeout=False)     # a transmission is left to finish
    assert await keep == "done"


async def test_a_service_loop_stops_when_a_kick_lands_just_before_the_stop():
    """The exact race: kick() sets the wake event, then stop() cancels in the same loop step. With the old
    ``wait_for(ev.wait(), 1.0)`` loop on Python 3.11 the cancellation was lost every time (50 of 50) and stop() hung."""
    ev = asyncio.Event()

    async def loop():
        while True:
            await wait_event(ev, 1.0)
            ev.clear()

    for _ in range(50):
        t = asyncio.create_task(loop())
        await asyncio.sleep(0.002)
        ev.set()
        await asyncio.sleep(0)
        assert await stop_task(t, 2.0) is True


async def test_stop_task_is_bounded():
    release = asyncio.Event()

    async def stubborn():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            await release.wait()                  # ignores its cancellation until released

    t = asyncio.create_task(stubborn())
    await asyncio.sleep(0)
    t0 = time.monotonic()
    assert await stop_task(t, 0.1) is False and time.monotonic() - t0 < 2
    release.set()
    await asyncio.sleep(0.01)
    assert t.done()
    assert await stop_task(None) is True
