# SPDX-License-Identifier: MIT
"""In-process event bus (asyncio).

Every state change is published as an :class:`Event` ``{seq, ts, type, data}``. Subscribers (the WebSocket hub, the
Telegram service, tests) get a bounded queue each; a slow subscriber loses its *oldest* events and is told how many
(``dropped``), it never blocks the publisher or grows memory. ``seq`` is monotonic for the process and given where the
event is fanned out, so the ring and every subscriber see events in ``seq`` order, and a WebSocket
client that reconnects can ask for what it missed from the ring buffer (``since``).

Event types are listed in :data:`TYPES` (the API documentation's event catalogue is generated from it).
"""
from __future__ import annotations

import asyncio
import collections
import itertools
import time
from dataclasses import dataclass, field

TYPES = {
    "status": "global status bar changed (radio, internet, telegram, alerts)",
    "radio.state": "radio backend connection / RX / TX / idle state",
    "radio.tx": "a transmission started or ended (kind, airtime, result)",
    "radio.rx": "a frame was received (kind, src, signal)",
    "radio.arm": "TX armed, disarmed or inhibited",
    "lease.state": "the radio's serial port was released to another program, is held by it, or was taken back",
    "message.new": "a message was created or received",
    "message.state": "a message changed state",
    "station.update": "a station was created or its data changed",
    "position.new": "a new position (current or history) was stored",
    "telemetry.rc23": "an RC2.3 v1 / D1 / DT1 report was accepted or rejected (kind, source, reason)",
    "dataonly.update": "a DATA ONLY transfer was created or changed state (simulation stage)",
    "hddata.update": "an HD DATA transfer changed or an object arrived (simulation prototype)",
    "audio.live": "a voice call is being received now (start, end); the audio itself is on /api/v1/audio/live",
    "voice.new": "a voice message was created or received",
    "voice.state": "a voice message changed state",
    "telegram.state": "Telegram connectivity changed",
    "network.state": "Internet / interface state changed",
    "system.metrics": "periodic CPU / RAM / temperature / disk sample",
    "alert": "an alert was raised or cleared",
    "log": "a structured log record (warning and above)",
    "sim": "simulator scenario event",
}


@dataclass
class Event:
    seq: int
    ts: float
    type: str
    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"seq": self.seq, "ts": self.ts, "type": self.type, "data": self.data}


class Subscription:
    def __init__(self, bus: "EventBus", maxsize: int, types: set[str] | None):
        self.bus = bus
        self.q: asyncio.Queue[Event] = asyncio.Queue(maxsize)
        self.types = types
        self.dropped = 0

    def offer(self, ev: Event) -> None:
        if self.types and ev.type not in self.types and ev.type.split(".")[0] not in self.types:
            return
        while True:
            try:
                self.q.put_nowait(ev)
                return
            except asyncio.QueueFull:
                try:
                    self.q.get_nowait()
                    self.dropped += 1
                except asyncio.QueueEmpty:  # pragma: no cover
                    pass

    async def get(self, timeout: float | None = None) -> Event:
        if timeout is None:
            return await self.q.get()
        from ..aio import wait_within
        return await wait_within(self.q.get(), timeout)

    def close(self) -> None:
        self.bus._subs.discard(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class EventBus:
    def __init__(self, ring: int = 2000):
        self._seq = itertools.count(1)
        self._subs: set[Subscription] = set()
        self.ring: collections.deque[Event] = collections.deque(maxlen=ring)
        self.published = 0
        self._sync_listeners: list = []

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, type_: str, data: dict | None = None) -> Event:
        """Safe from any thread: a call from outside the event loop's thread is handed to the loop. The returned event's
        ``seq`` is 0 until the loop has fanned it out."""
        loop = getattr(self, "_loop", None)
        if loop is not None:
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is not loop and not loop.is_closed():
                ev = Event(0, time.time(), type_, data or {})
                loop.call_soon_threadsafe(self._fanout, ev)
                return ev
        ev = Event(0, time.time(), type_, data or {})
        self._fanout(ev)
        return ev

    def _fanout(self, ev: Event) -> Event:
        ev.seq = next(self._seq)        # numbered here, not at publish: another thread's event is not overtaken in seq
        self.ring.append(ev)
        self.published += 1
        for s in list(self._subs):
            s.offer(ev)
        for fn in list(self._sync_listeners):
            try:
                fn(ev)
            except Exception:  # noqa: BLE001  - a listener never breaks the publisher
                pass
        return ev

    def listen(self, fn) -> None:
        """A synchronous listener (called in the publisher's context; must be quick)."""
        self._sync_listeners.append(fn)

    def subscribe(self, maxsize: int = 500, types: set[str] | None = None) -> Subscription:
        s = Subscription(self, maxsize, types)
        self._subs.add(s)
        return s

    def since(self, seq: int) -> list[Event]:
        return [e for e in self.ring if e.seq > seq]

    @property
    def last_seq(self) -> int:
        return self.ring[-1].seq if self.ring else 0

    @property
    def subscribers(self) -> int:
        return len(self._subs)
