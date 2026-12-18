# SPDX-License-Identifier: MIT
"""Simulation of the proposed F7 delivery contract (gateway/docs/integration/RELIABLE_MESSAGING_PROPOSAL.md on
feature/gateway; a PROPOSAL, firmware not implemented) and a single-owner sender that cannot double-retry.

One message has exactly ONE reliability owner:
  NONE      plain SMS / broadcast / non-ack-capable station: sent once, never retried, never claims delivery
  VD_ACK    short text (<= 80 B): VD type-6 ack, immediate when the radio has F7; retries reuse the same id
  APL_ACK   larger transfers: APL selective ACK (see `reliability.AplReliability`); VD acks are not used for it

Label: SIMULATION (a model of the contract, not firmware behaviour).
"""
from __future__ import annotations

import dataclasses
import random
from collections import OrderedDict

from m17link import vdata

NONE, VD_ACK, APL_ACK = "NONE", "VD_ACK", "APL_ACK"
DEDUP_ENTRIES, DEDUP_S = 16, 600.0


class Owner:
    """Registry that refuses a second owner for the same message id."""

    def __init__(self):
        self._o: dict[int, str] = {}

    def claim(self, msg_id: int, who: str) -> None:
        if self._o.setdefault(msg_id, who) != who:
            raise RuntimeError(f"message {msg_id} already owned by {self._o[msg_id]}: no second ack/retry layer")


@dataclasses.dataclass
class F7Radio:
    """Receiving handheld with 'Send receipts' on. Acks immediately (F7); a repeated (src,id) gets result 1."""
    send_receipts: bool = True
    f7: bool = True
    seen: "OrderedDict[tuple, float]" = dataclasses.field(default_factory=OrderedDict)
    displayed: list = dataclasses.field(default_factory=list)
    acks_sent: int = 0

    def rx(self, raw: bytes, src: int, now: float = 0.0):
        m = vdata.decode(raw)
        key = (src, m.id)
        dup = key in self.seen and now - self.seen[key] < DEDUP_S
        if not dup:
            self.seen[key] = now
            while len(self.seen) > DEDUP_ENTRIES:
                self.seen.popitem(last=False)
            self.displayed.append(m.as_text())
        if m.flags & vdata.F_ACKREQ and self.send_receipts:
            self.acks_sent += 1
            res = vdata.ACK_DUP if dup else vdata.ACK_OK
            return vdata.Message.ack(m.id, res, id=0x8000 | (self.acks_sent & 0x7FFF)).encode(), self.f7
        return None, False


@dataclasses.dataclass
class SendReport:
    mode: str
    transmissions: int
    delivered: bool            # an ack was seen (never true for NONE)
    final: str
    displayed_once: bool


def send_text(text: str, msg_id: int, mode: str, radio: F7Radio, p_data: float = 0.0, p_ack: float = 0.0,
              max_attempts: int = 4, seed: int = 0, owner: Owner | None = None, src: int = 1) -> SendReport:
    """Sender side. `p_data`/`p_ack` are loss probabilities of the data frame and of the ack on the air."""
    rng = random.Random(seed)
    (owner or Owner()).claim(msg_id, mode)
    if mode == APL_ACK:
        raise ValueError("APL_ACK carries transfers, not VD text; use AplReliability")
    ackreq = mode == VD_ACK
    raw = vdata.Message.text(text, id=msg_id, ack=ackreq).encode()
    attempts = max_attempts if mode == VD_ACK else 1
    tx, ok = 0, False
    for _ in range(attempts):
        tx += 1
        if rng.random() < p_data:
            continue
        reply, immediate = radio.rx(raw, src)
        if reply is not None and rng.random() >= p_ack:
            a = vdata.decode(reply)
            if a.as_ack()[0] == msg_id:
                ok = True
                break
    n = radio.displayed.count(text)
    final = "ACKED" if ok else ("SENT_UNCONFIRMED" if mode == NONE else "GAVE_UP")
    return SendReport(mode, tx, ok, final, n == 1)
