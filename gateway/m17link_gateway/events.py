# SPDX-License-Identifier: MIT
"""In-process event bus. Any thread publishes; subscribers are plain callbacks (called in the publisher's thread) or
asyncio queues (delivered on their loop). Each event carries a monotonically increasing sequence number, so a
WebSocket client that reconnects can ask for what it missed (`since`) from a bounded ring.

Event names (docs/phase10/API.md): radio.connected, radio.disconnected, radio.status, message.received,
message.queued, message.submitted, message.delivered, message.failed, message.state, queue.updated,
transfer.progress, voice.received, device.heard, metrics.updated, gateway.health, telegram.out.
"""
from __future__ import annotations

import asyncio
import itertools
import threading
import time
from collections import deque
from typing import Callable

from .db import utcnow


RESYNC: dict = {"event": "_resync"}     # queue marker: this subscriber lost events


class EventBus:
    def __init__(self, ring: int = 1000):
        self._lock = threading.Lock()
        self._seq = itertools.count(1)
        self._ring: deque = deque(maxlen=ring)
        self._subs: list[Callable[[dict], None]] = []
        self._queues: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self.published = 0
        self.dropped = 0

    def publish(self, name: str, data: dict | None = None) -> dict:
        with self._lock:
            ev = {"seq": next(self._seq), "event": name, "at": utcnow(), "t": time.time(), "data": data or {}}
            self._ring.append(ev)
            subs = list(self._subs)
            queues = list(self._queues)
            self.published += 1
        for fn in subs:
            try:
                fn(ev)
            except Exception:  # noqa: BLE001  a subscriber's fault must not stop the publisher
                pass
        for loop, q in queues:
            try:
                loop.call_soon_threadsafe(self._put, q, ev)
            except RuntimeError:     # the loop is closed: drop the subscriber
                self.unsubscribe_queue(q)
        return ev

    def _put(self, q: asyncio.Queue, ev: dict) -> None:
        if q.full():
            # a client too slow to keep up never blocks the gateway: its backlog is dropped and replaced by one
            # RESYNC marker, so it knows to reload the state instead of silently missing events
            while not q.empty():
                q.get_nowait()
                self.dropped += 1
            q.put_nowait(RESYNC)
            self.dropped += 1        # ev itself
            return
        q.put_nowait(ev)

    def subscribe(self, fn: Callable[[dict], None]) -> None:
        with self._lock:
            self._subs.append(fn)

    def unsubscribe(self, fn: Callable[[dict], None]) -> None:
        with self._lock:
            if fn in self._subs:
                self._subs.remove(fn)

    def subscribe_queue(self, loop: asyncio.AbstractEventLoop, maxsize: int = 500) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        with self._lock:
            self._queues.append((loop, q))
        return q

    def unsubscribe_queue(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._queues = [(lp, x) for lp, x in self._queues if x is not q]

    def since(self, seq: int) -> tuple[list[dict], bool]:
        """Events after seq still in the ring; complete=False when some were already dropped from it."""
        with self._lock:
            evs = [e for e in self._ring if e["seq"] > seq]
            oldest = self._ring[0]["seq"] if self._ring else None
        complete = oldest is None or seq >= oldest - 1
        return evs, complete

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._ring[-1]["seq"] if self._ring else 0

    @property
    def clients(self) -> int:
        with self._lock:
            return len(self._queues)
