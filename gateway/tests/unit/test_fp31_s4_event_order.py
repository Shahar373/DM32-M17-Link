# SPDX-License-Identifier: MIT
"""HOST. An event published from another thread may be fanned out after a later one of the loop: seq must still be the order."""
from __future__ import annotations

import asyncio
import threading

import pytest

from m17link_vgw.events import EventBus

pytestmark = pytest.mark.asyncio


async def test_events_are_numbered_in_the_order_they_are_delivered():
    bus = EventBus()
    bus.bind_loop(asyncio.get_running_loop())
    seen = []
    with bus.subscribe() as sub:
        bus.listen(lambda ev: seen.append(ev.seq))
        bus.publish("log", {"n": "first"})
        t = threading.Thread(target=bus.publish, args=("log", {"n": "thread"}))
        t.start()
        t.join()                                  # published, and not yet fanned out: the loop has not run since
        bus.publish("log", {"n": "second"})
        got = [await sub.get(5) for _ in range(3)]
    assert [e.seq for e in got] == [1, 2, 3] == seen == [e.seq for e in bus.ring]
    assert [e.data["n"] for e in got] == ["first", "second", "thread"]
    # a client that lost its line after the second one asks since=2 and gets the thread's event
    assert [e.data["n"] for e in bus.since(2)] == ["thread"]
    assert bus.last_seq == 3
