# SPDX-License-Identifier: MIT
"""Virtual-clock model of the reliable-messaging contract of PR #40 (`docs/protocol/RELIABLE_MESSAGING.md`, contract 1.0,
firmware `CONFIG_M17LINK_RELIABLE`) and of the gateway's receiver/sender roles (section 8 of that document).

What is modelled (names and constants are the document's, section numbers in brackets):
  * sender: AWAITING after the radio reports it sent; the SAME bytes (same id) again after n x 6 s; at most 3 on-air
    transmissions; then UNKNOWN; a late acknowledgement still turns UNKNOWN into DELIVERED; REJECTED is never retried;
    a busy channel / busy slot is a deferral (2 s, at most 30), not an attempt; EXPIRED after 90 s not on air [3, 5]
  * receiver: acknowledges only a message addressed to its own address that asks for a receipt (never a broadcast), as an
    independent packet after 400 ms + (id mod 4) x 100 ms; a repeat is not shown again but is acknowledged again with
    result 1; duplicate filter key = (source, id, type, message CRC-16), 10 min, 16 entries, texts and statuses only [2, 4]
  * modes: NONE (plain SMS / broadcast / non-ack-capable: once, never retried, never claims delivery), VD_ACK (this),
    APL_ACK (large transfers: the APL selective ACK of `reliability.AplReliability`; never combined with VD_ACK)

Single owner: the endpoint that originated a message owns its retries. A relay (Gateway) that forwards a received message
does not retry the first hop for the originator, and a message id is owned by exactly one mode (`Owner`).
Label: SIMULATION of a contract; the firmware of PR #40 is itself only host-tested (not on a radio).
"""
from __future__ import annotations

import dataclasses
import heapq
import random
from collections import OrderedDict

from m17link import vdata

NONE, VD_ACK, APL_ACK = "NONE", "VD_ACK", "APL_ACK"
QUEUED, AWAITING, DELIVERED, REJECTED, UNKNOWN, EXPIRED, SENT = (
    "QUEUED", "AWAITING", "DELIVERED", "REJECTED", "UNKNOWN", "EXPIRED", "SENT")
MAX_TRIES, ACK_WAIT_MS, DEFER_MS, MAX_DEFERS, EXPIRE_MS, ACK_DELAY_MS = 3, 6000, 2000, 30, 90_000, 400
DEDUP_ENTRIES, DEDUP_MS = 16, 600_000
BROADCAST = 0xFFFFFFFFFFFF


class Owner:
    """Refuses a second owner (reliability mode) for the same (originator, id)."""

    def __init__(self):
        self._o: dict = {}

    def claim(self, key, who: str) -> None:
        if self._o.setdefault(key, who) != who:
            raise RuntimeError(f"message {key} already owned by {self._o[key]}: no second ack/retry layer")


def _crc(raw: bytes) -> int:
    return int.from_bytes(raw[-2:], "big")


@dataclasses.dataclass
class Receiver:
    addr: int
    send_receipts: bool = True
    seen: "OrderedDict[tuple, int]" = dataclasses.field(default_factory=OrderedDict)
    displayed: list = dataclasses.field(default_factory=list)
    acks_scheduled: int = 0

    def rx(self, raw: bytes, src: int, now: int):
        """Returns (ack_bytes, send_at_ms, dst) or None."""
        m = vdata.decode(raw)
        if m.flags & vdata.F_DST and m.dst != self.addr and m.dst != BROADCAST:
            return None                                   # a message for someone else: neither shown nor acknowledged
        broadcast = not (m.flags & vdata.F_DST) or m.dst == BROADCAST
        dup = False
        if m.type in (vdata.TEXT, vdata.STATUS):          # reports, acks and link tests are idempotent: not filtered
            key = (src, m.id, m.type, _crc(raw))
            dup = key in self.seen and now - self.seen[key] < DEDUP_MS
            if not dup:
                self.seen[key] = now
                while len(self.seen) > DEDUP_ENTRIES:
                    self.seen.popitem(last=False)
                self.displayed.append(m.as_text())
        if m.flags & vdata.F_ACKREQ and not broadcast and self.send_receipts:
            self.acks_scheduled += 1
            ack = vdata.Message.ack(m.id, vdata.ACK_DUP if dup else vdata.ACK_OK, id=0x8000 | self.acks_scheduled,
                                    dst=src).encode()
            return ack, now + ACK_DELAY_MS + (m.id % 4) * 100, src
        return None


@dataclasses.dataclass
class Link:
    """The air between two stations (half-duplex, one frequency)."""
    p_data: float = 0.0
    p_ack: float = 0.0
    busy: list = dataclasses.field(default_factory=list)          # [(from_ms, to_ms)] channel / slot busy
    seed: int = 0

    def __post_init__(self):
        self.rng = random.Random(self.seed)

    def is_busy(self, t: int) -> bool:
        return any(a <= t < b for a, b in self.busy)


@dataclasses.dataclass
class Report:
    mode: str
    state: str
    transmissions: int
    deferrals: int
    displayed: int
    acks_sent: int
    finished_ms: int
    timeline: list


def run(text: str, msg_id: int, mode: str, rx: Receiver, link: Link, *, src: int = 1, dst: int | None = None,
        peer_alive: bool = True, owner: Owner | None = None, late_ack_ms: int | None = None,
        radio_refusals: int = 0, horizon_ms: int = 200_000) -> Report:
    """Drive one message to its end on a virtual clock. `late_ack_ms`: the receiver's ack is delayed by that much extra.
    `radio_refusals`: the radio refuses the first n send attempts (SLOT_BUSY), which are deferrals, not attempts."""
    if mode == APL_ACK:
        raise ValueError("APL_ACK carries transfers, not VD text; use reliability.AplReliability")
    (owner or Owner()).claim((src, msg_id), mode)
    dst = rx.addr if dst is None else dst
    ackreq = mode == VD_ACK
    msg = vdata.Message.text(text, id=msg_id, ack=ackreq, dst=dst)
    raw = msg.encode()
    ev: list = []
    seq = [0]
    tl: list = []

    def at(t, fn, *a):
        seq[0] += 1
        heapq.heappush(ev, (t, seq[0], fn, a))

    st = {"state": QUEUED, "tx": 0, "defers": 0, "refused": radio_refusals, "deadline": None, "end": 0}

    def try_send(t):
        if st["state"] in (DELIVERED, REJECTED, EXPIRED, UNKNOWN, SENT):
            return
        if st["state"] == QUEUED and t >= EXPIRE_MS:
            st["state"] = EXPIRED
            tl.append((t, "EXPIRED"))
            return
        if link.is_busy(t) or st["refused"] > 0:
            if st["refused"] > 0:
                st["refused"] -= 1
            st["defers"] += 1
            tl.append((t, "defer"))
            if st["defers"] > MAX_DEFERS:
                st["state"] = EXPIRED
                tl.append((t, "EXPIRED"))
                return
            at(t + DEFER_MS, try_send)
            return
        st["tx"] += 1
        tl.append((t, f"tx{st['tx']}"))
        if link.rng.random() >= link.p_data and peer_alive:
            r = rx.rx(raw, src, t)
            if r is not None:
                ack, when, to = r
                if link.rng.random() >= link.p_ack and to == src:
                    at(when + (late_ack_ms or 0), on_ack, ack)
        if not ackreq:
            st["state"] = SENT
            return
        st["state"] = AWAITING
        st["deadline"] = t + st["tx"] * ACK_WAIT_MS
        at(st["deadline"], on_deadline, st["tx"])

    def on_deadline(t, n):
        if st["state"] != AWAITING or n != st["tx"]:
            return
        if st["tx"] >= MAX_TRIES:
            st["state"] = UNKNOWN
            tl.append((t, "UNKNOWN"))
            return
        try_send(t)

    def on_ack(t, ack):
        a = vdata.decode(ack)
        acked, res = a.as_ack()
        if acked != msg_id or a.dst != src:
            return
        if st["state"] in (AWAITING, UNKNOWN):
            st["state"] = REJECTED if res == vdata.ACK_REJECT else DELIVERED
            tl.append((t, st["state"]))
            st["end"] = t

    at(0, try_send)
    while ev:
        t, _, fn, a = heapq.heappop(ev)
        if t > horizon_ms:
            break
        st["end"] = max(st["end"], t)
        fn(t, *a)
    return Report(mode, st["state"], st["tx"], st["defers"], rx.displayed.count(text), rx.acks_scheduled,
                  tl[-1][0] if tl else 0, tl)
