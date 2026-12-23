# SPDX-License-Identifier: MIT
"""HD DATA transfer: sender and receiver state machines and a discrete-event half-duplex channel (SIMULATION).

Rules the machines keep:
  * data frames are repeated only when an ACK bitmap, or a receiver that proves it was listening all along, says they are missing;
  * silence is answered with a QUERY (no data); when the queries run out the result is UNKNOWN or INTERRUPTED, both final;
  * a receiver delivers an object once: length and CRC-32 checked, remembered by (source, session, CRC-32)."""
from __future__ import annotations

import dataclasses
import random
import zlib

from .hdproto import MCS, WINDOW

DELIVERED, UNKNOWN, INTERRUPTED, REJECTED, CANCELLED = "DELIVERED", "UNKNOWN", "INTERRUPTED", "REJECTED", "CANCELLED"
QUERY, CANCEL = 1, 2
COMPLETE, NOT_SEEN, REFUSED = 1, 2, 4                 # ACK flags
MAX_QUERY, MAX_ROUNDS = 3, 12


@dataclasses.dataclass
class Msg:
    kind: str                                         # data | ack | control
    src: str
    session: int
    frames: dict = dataclasses.field(default_factory=dict)
    block: int = 0
    mcs: int = 1
    meta: dict = dataclasses.field(default_factory=dict)
    flags: int = 0

    @property
    def air(self):
        """Seconds: preamble, header twice, frames, end words, padded to the transmitter's 30 ms slot."""
        s = 192 + 384 + 192 * len(self.frames) + 48
        return -(-s // 144) * .03


class Sender:
    def __init__(self, me, data: bytes, session, mcs=1):
        self.me, self.data, self.session, self.mcs, self.n = me, data, session, mcs, MCS[mcs]
        self.crc = zlib.crc32(data)
        self.chunks = [data[i:i + self.n] for i in range(0, len(data), self.n)] or [b""]
        self.blocks = -(-len(self.chunks) // WINDOW)
        if self.blocks > 256:
            raise ValueError("object too large for one session")
        self.block, self.missing = 0, set(range(self.block_frames(0)))
        self.sent_all, self.state, self.queries, self.rounds, self.first_air = False, "SENDING", 0, 0, None
        self.stats = {"data_frames": 0, "repeats": 0, "queries": 0}

    def block_frames(self, b):
        return min(WINDOW, len(self.chunks) - b * WINDOW)

    @property
    def final(self):
        return self.state in (DELIVERED, UNKNOWN, INTERRUPTED, REJECTED, CANCELLED)

    def next(self, now):
        """The next burst to key, or None."""
        if self.final:
            return None
        if self.first_air is None:
            self.first_air = now
        if self.state == "SENDING":
            if self.rounds >= MAX_ROUNDS:
                self.state = INTERRUPTED              # answers keep coming, the frames do not: known to be incomplete
                return None
            f = {i: self.chunks[self.block * WINDOW + i] for i in self.missing}
            self.stats["data_frames"] += len(f)
            self.stats["repeats"] += len(f) if self.rounds else 0
            self.rounds += 1
            if self.block == self.blocks - 1:
                self.sent_all = True
            self.state = "WAIT"
            return Msg("data", self.me, self.session, f, self.block, self.mcs,
                       {"bytes": len(self.data), "crc": self.crc, "block_frames": self.block_frames(self.block), "blocks": self.blocks})
        if self.queries >= MAX_QUERY:
            self.state = UNKNOWN if self.sent_all else INTERRUPTED
            return None
        self.queries += 1
        self.stats["queries"] += 1
        m = Msg("control", self.me, self.session, block=self.block, mcs=QUERY, meta={"crc": self.crc})
        self.asked = now + m.air                      # when the receiver has heard the question, at the earliest
        return m

    def on_ack(self, m: Msg, now):
        if self.final or m.session != self.session or self.state != "WAIT":
            return
        if m.flags & COMPLETE:
            if m.meta["crc"] == self.crc:
                self.state = DELIVERED
            return
        if m.flags & REFUSED:
            self.state = REJECTED
            return
        self.queries = 0
        if m.flags & NOT_SEEN:
            # safe to send again only if its memory reaches back to before our first transmission
            if m.meta["memory_s"] >= self.asked - self.first_air and self.block == 0:
                self.missing, self.state = set(range(self.block_frames(0))), "SENDING"
            else:
                self.state = UNKNOWN if self.sent_all else INTERRUPTED
            return
        if m.block != self.block:
            return
        self.missing = set(range(self.block_frames(self.block))) - m.meta["got"]
        if not self.missing:
            if self.block == self.blocks - 1:
                self.state = UNKNOWN                  # everything arrived but the object check failed or was not reported
                return
            self.block, self.rounds = self.block + 1, 0
            self.missing = set(range(self.block_frames(self.block)))
        self.state = "SENDING"

    def resume(self):
        """The operator's own action after INTERRUPTED or UNKNOWN: asks first, never sends data blind."""
        assert self.state in (INTERRUPTED, UNKNOWN)
        self.state, self.queries, self.rounds = "WAIT", 0, 0


class Receiver:
    """One transfer at a time, bounded memory. `answer`: the operator's switch for receipts; off = receive only."""

    def __init__(self, me, now=0.0, max_bytes=65536, ttl=120.0, remember=16, answer=True):
        self.me, self.max_bytes, self.ttl, self.remember, self.answer = me, max_bytes, ttl, remember, answer
        self.partial, self.done, self.delivered, self.memory_from = None, [], [], now
        self.stats = {"duplicate_frames": 0, "evicted_partials": 0, "crc_failures": 0, "peak_bytes": 0}

    def _ack(self, m, flags=0, **meta):
        return Msg("ack", self.me, m.session, block=m.block, meta=meta, flags=flags) if self.answer else None

    def on(self, m: Msg, now):
        """A burst whose header was received; m.frames holds only the frames that passed their CRC."""
        key = (m.src, m.session, m.meta["crc"])
        if key in self.done:
            return self._ack(m, COMPLETE, crc=m.meta["crc"])
        p = self.partial
        if p and now - p["t"] > self.ttl:
            p = self.partial = None
            self.stats["evicted_partials"] += 1
            self.memory_from = now
        if m.kind == "control":
            if not (p and p["key"] == key):
                return self._ack(m, NOT_SEEN, memory_s=now - self.memory_from)
        else:
            if m.meta["bytes"] > self.max_bytes:
                return self._ack(m, REFUSED)
            if p and p["key"] != key:
                return self._ack(m, REFUSED)          # busy with another transfer: never dropped for a newcomer before its TTL
            if not p:
                p = self.partial = {"key": key, "t": now, "blocks": {}, "size": 0, "meta": m.meta}
            p["t"] = now
            b = p["blocks"].setdefault(m.block, {})
            self.stats["duplicate_frames"] += len(b.keys() & m.frames.keys())
            p["size"] += sum(len(x) for i, x in m.frames.items() if i not in b)
            b.update(m.frames)
            size = p["size"]
            self.stats["peak_bytes"] = max(self.stats["peak_bytes"], size)
            if size >= m.meta["bytes"]:
                obj = b"".join(q[i] for _, q in sorted(p["blocks"].items()) for i in sorted(q))
                if zlib.crc32(obj) == m.meta["crc"] and len(obj) == m.meta["bytes"]:
                    self.delivered.append(obj)
                    self.done.append(key)
                    if len(self.done) > self.remember:
                        self.done.pop(0)
                        self.memory_from = now
                    self.partial = None
                    return self._ack(m, COMPLETE, crc=m.meta["crc"])
                self.stats["crc_failures"] += 1
                self.partial = None
                return self._ack(m, REFUSED)
        return self._ack(m, got=set(p["blocks"].get(m.block, {})))


def transfer(tx: Sender, rx: Receiver, header_loss=0.0, frame_loss=0.0, turn=0.15, now=0.0, rng=None, burst_len=1.0, script=None, back_loss=None):
    """Runs to a final state. Loss: independent, or in runs of mean `burst_len` frames. script(kind, n) -> None | "lose" | "duplicate" |
    "restart_rx" forces events in tests. Returns (seconds until the sender knows, air seconds of both stations)."""
    rng = rng or random.Random(1)
    back = header_loss if back_loss is None else back_loss
    bad, n, air = False, 0, 0.0
    while (m := tx.next(now)) is not None:
        ev = script(m.kind, n) if script else None
        n += 1
        now += turn + m.air
        air += m.air
        got = {}
        for i, p in sorted(m.frames.items()):
            if burst_len > 1:
                bad = rng.random() < (1 - 1 / burst_len if bad else frame_loss / burst_len / max(1e-9, 1 - frame_loss))
                lost = bad
            else:
                lost = rng.random() < frame_loss
            if not lost:
                got[i] = p
        if ev == "restart_rx":
            rx.__init__(rx.me, now, rx.max_bytes, rx.ttl, rx.remember, rx.answer)
        a = None
        if rng.random() >= header_loss and ev != "lose":
            for _ in range(2 if ev == "duplicate" else 1):
                a = rx.on(dataclasses.replace(m, frames=got), now)
        if a is not None:
            now += turn + a.air
            air += a.air
            ev = script("ack", n) if script else None
            n += 1
            if rng.random() >= back and ev != "lose":
                tx.on_ack(a, now)
                if ev == "duplicate":
                    tx.on_ack(a, now)
                continue
        now += .5                                     # waits past the answer's latest start
    return now, air
