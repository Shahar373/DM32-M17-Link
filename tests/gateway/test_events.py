# SPDX-License-Identifier: MIT
"""The event bus: ordering, the replay ring, and a slow subscriber that is told to resync, never silently starved."""
import asyncio

from m17link_gateway.events import RESYNC, EventBus


def test_slow_subscriber_gets_resync_marker():
    bus = EventBus(ring=50)

    async def run():
        loop = asyncio.get_running_loop()
        q = bus.subscribe_queue(loop, maxsize=5)
        for i in range(12):
            bus.publish("t", {"i": i})
        await asyncio.sleep(0.05)       # let call_soon_threadsafe deliver
        out = []
        while not q.empty():
            out.append(q.get_nowait())
        return out

    out = asyncio.run(run())
    assert RESYNC in out                 # the overflow is signalled
    after = out[out.index(RESYNC) + 1:]
    seqs = [e["seq"] for e in after]
    assert seqs == sorted(seqs)          # what follows is in order
    assert bus.dropped > 0


def test_since_reports_incomplete_after_ring_wrap():
    bus = EventBus(ring=10)
    for i in range(30):
        bus.publish("t", {"i": i})
    evs, complete = bus.since(5)
    assert not complete and len(evs) == 10
    evs, complete = bus.since(25)
    assert complete and [e["seq"] for e in evs] == [26, 27, 28, 29, 30]
