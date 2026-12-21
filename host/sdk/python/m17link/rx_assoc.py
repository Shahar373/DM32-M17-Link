# SPDX-License-Identifier: MIT
"""Which packet did the radio measure? Pairs a received packet with its RX_META by the radio's receive event id (RC2.3 C5,
docs/protocol/KISS_INTERFACE.md 2.4.1). READ ONLY: it sends nothing.

A measurement is given to a packet only when the event id, the packet CRC and the LSF CRC all agree, once, within a short
time. Arrival order never decides. Everything else is UNKNOWN with the reason: a wrong level is worse than none.

All state is one bounded table with a time limit, so a wrapped event id (65536 packets later) meets an empty slot."""
from __future__ import annotations

import time
from collections import Counter, OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Optional

from . import kiss as K

WAIT_S = 0.5            # a packet waits this long for its RX_META, then goes on without one
KEEP_S = 2.0            # an id stays known this long: an early RX_META, and what was already used or spoiled
MAX_AGE_S = 2.0         # a measurement older than this when it was sent is not of this packet
TABLE_MAX = 32          # ids known at once; the oldest goes first


@dataclass(frozen=True)
class RxSignal:
    """What is known of one packet's level. ``rssi_dbm`` only for a dBm basis; a raw reading is in ``raw``."""
    rssi_dbm: Optional[int] = None
    raw: Optional[int] = None
    basis: Optional[str] = None            # "raw" | "estimated" | "calibrated", as the radio declared it
    measured_at: Optional[float] = None    # host clock: arrival of the RX_META minus the age it states
    reason: str = "matched"                # why there is no measurement, or "matched"

    @property
    def known(self) -> bool:
        return self.rssi_dbm is not None


def unknown(reason: str) -> RxSignal:
    return RxSignal(reason=reason)


@dataclass
class _Slot:
    state: str                   # "packet" waits for its meta | "meta" waits for its packet | "used" | "spoiled"
    at: float
    key: tuple[int, int]         # packet CRC, LSF CRC
    token: Any = None
    meta: Any = None


class RxAssociator:
    """``packet()`` and ``meta()`` as the frames come in, ``expire()`` now and then, ``reset()`` when the link breaks.

    Each packet is answered exactly once with ``on_signal(token, RxSignal)``, possibly during the call that brought it."""

    def __init__(self, on_signal: Callable[[Any, RxSignal], None], clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time):
        self.on_signal, self.clock, self.wall = on_signal, clock, wall
        self.counters: Counter = Counter()
        self._slots: OrderedDict[int, _Slot] = OrderedDict()

    def __len__(self) -> int:
        return len(self._slots)

    # ---- input --------------------------------------------------------------------------------------------------------
    def packet(self, ev, token) -> None:  # noqa: ANN001
        """A CRC-checked port 1 packet (client.RxPacket)."""
        self.expire()
        if ev.event_id is None or not ev.lsf:
            return self._answer(token, unknown("unsupported"))
        key = (K.crc16(ev.data), int.from_bytes(ev.lsf[28:30], "big"))
        s = self._slots.get(ev.event_id)
        if s is None:
            self._add(ev.event_id, _Slot("packet", self.clock(), key, token))
        elif s.state == "meta" and s.key == key:
            self._use(s)
            self._answer(token, self._signal(s.meta))
        elif s.state in ("packet", "used") and s.key == key:
            self._answer(token, unknown("duplicate"))           # the frame came twice: the measurement is the first one's
        else:
            self._spoil(s)
            self._answer(token, unknown("conflict"))

    def meta(self, m: K.RxMeta) -> None:
        self.expire()
        if m.kind != K.META_PACKET:
            return
        if m.ident is None:
            self.counters["meta_damaged" if m.ident_bad else "meta_without_id"] += 1
            return
        i = m.ident
        key = (i.pkt_crc, i.lsf_crc)
        s = self._slots.get(i.event_id)
        if s is None:
            self._add(i.event_id, _Slot("meta", self.clock(), key, meta=m))
        elif s.state == "packet" and s.key == key:
            self._use(s)
            self._answer(s.token, self._signal(m))
        elif s.state == "used" and s.key == key:
            self.counters["meta_repeated"] += 1
        elif s.state == "meta" and s.key == key and self._same(s.meta, m):
            self.counters["meta_repeated"] += 1
        else:
            self._spoil(s)

    def expire(self) -> None:
        now = self.clock()
        for eid, s in list(self._slots.items()):
            if s.state == "packet" and now - s.at >= WAIT_S:
                self._use(s)                                     # a later RX_META finds the id used, never another packet
                self._answer(s.token, unknown("no_meta"))
            if now - s.at >= KEEP_S:
                self._drop(eid)

    def reset(self) -> None:
        """The link or the radio restarted: ids start again, so nothing from before may meet anything after."""
        for eid in list(self._slots):
            self._drop(eid, "link_reset")

    # ---- internals ----------------------------------------------------------------------------------------------------
    @staticmethod
    def _same(a: K.RxMeta, b: K.RxMeta) -> bool:
        return (a.rssi_dbm, a.ident.basis) == (b.rssi_dbm, b.ident.basis)

    def _add(self, eid: int, s: _Slot) -> None:
        while len(self._slots) >= TABLE_MAX:
            self._drop(next(iter(self._slots)), "overflow")
        self._slots[eid] = s

    def _drop(self, eid: int, reason: str = "no_meta") -> None:
        s = self._slots.pop(eid)
        if s.state == "packet":
            self._answer(s.token, unknown(reason))
        elif s.state == "meta":
            self.counters["meta_without_packet"] += 1

    @staticmethod
    def _use(s: _Slot) -> None:
        s.state = "used"

    def _spoil(self, s: _Slot) -> None:
        """Two different things claim one id: neither gets a measurement, and the id is dead until it expires."""
        waiting, s.state = s.state == "packet", "spoiled"
        self.counters["conflicts"] += 1
        if waiting:
            self._answer(s.token, unknown("conflict"))

    def _signal(self, m: K.RxMeta) -> RxSignal:
        i = m.ident
        basis = K.RSSI_BASIS.get(i.basis)
        if basis is None or m.rssi_dbm is None:
            return unknown("not_measured")
        if i.age_ms is None or i.age_ms > MAX_AGE_S * 1000:
            return unknown("stale")
        at = (self.wall() if m.rx_at is None else m.rx_at) - i.age_ms / 1000
        if i.basis == K.RSSI_RAW:
            return RxSignal(None, m.rssi_dbm, basis, at, "raw_only")
        return RxSignal(m.rssi_dbm, None, basis, at)

    def _answer(self, token, sig: RxSignal) -> None:  # noqa: ANN001
        self.counters[sig.reason] += 1
        self.on_signal(token, sig)
