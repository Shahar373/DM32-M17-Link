# SPDX-License-Identifier: MIT
"""Application-side delivery model for reliable addressed messages (PROPOSAL stage R1, SIMULATION only).

Status: the interface and the pure state logic. **Nothing here puts a packet on the air.** The packet contract (ACKREQ +
DST VD text, type 6 ack, the firmware's immediate-ack request F7) belongs to ``docs/protocol/M17LINK_VD.md`` and is being
settled with the firmware session; this module only decides *whether* a retry or a receipt wait is legitimate and *what to
call the outcome*, using the existing message states (``core/messages.py``). It adds no wire format and no protocol.

Rules (operator decisions, RELIABLE_MESSAGING_PROPOSAL.md §3):
* ordinary broadcast (@ALL) and plain SMS (type 0x05, no ack mechanism) are never retried automatically;
* an addressed message to a station marked ack-capable *and* a backend that can carry the exchange may use ACKREQ;
* a retry reuses the same wire id (the receiver's duplicate rule answers "duplicate"), is bounded, never passes the
  message's expiry, and passes the full TX gate again (armed, budgets, listen before talk; unknown channel = wait);
* delivered means a receipt from that station for that id; a Bot API acceptance or a transmission alone is never delivery.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

PLAIN_SMS, VD_ACK = "plain_sms", "vd_ack"
VD_TEXT_MAX_BYTES = 80                      # M17LINK_VD.md type 1 (about 40 Hebrew letters)


class Delivery(str, Enum):
    NOT_APPLICABLE = "not_applicable"       # plain SMS / broadcast: transmitted, no receipt mechanism (honest label)
    AWAITING_RECEIPT = "awaiting_receipt"
    RECEIPT_RECEIVED = "receipt_received"   # result 0 ok, or 1 duplicate (also delivered)
    REJECTED = "rejected"                   # result 2: the peer refused it
    RECEIPT_MISSING = "receipt_missing"     # attempts exhausted without a receipt: outcome unknown, never "delivered"
    RETRY_DUE = "retry_due"


@dataclass(frozen=True)
class Policy:
    enabled: bool = False
    ack_timeout_s: float = 30.0
    max_attempts: int = 3
    ack_capable: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Plan:
    mode: str                               # PLAIN_SMS | VD_ACK
    reason: str


def plan(policy: Policy, *, dst: str, text: str, backend_can_ack: bool) -> Plan:
    """How a message should be sent. Anything not clearly eligible stays a plain SMS (today's behaviour)."""
    d = (dst or "").upper()
    if not policy.enabled:
        return Plan(PLAIN_SMS, "reliable messaging is off")
    if d in ("", "@ALL") or d.startswith("@"):
        return Plan(PLAIN_SMS, "broadcast: no receipt mechanism, never retried")
    if d not in {s.upper() for s in policy.ack_capable}:
        return Plan(PLAIN_SMS, "station not marked ack-capable")
    if not backend_can_ack:
        return Plan(PLAIN_SMS, "this radio path cannot carry the acknowledgement exchange (firmware F7 pending)")
    if len(text.encode("utf-8")) > VD_TEXT_MAX_BYTES:
        return Plan(PLAIN_SMS, f"text longer than {VD_TEXT_MAX_BYTES} bytes does not fit one VD message")
    return Plan(VD_ACK, "addressed to an ack-capable station")


def next_step(policy: Policy, p: Plan, *, attempts: int, transmitted_at: float | None, now: float,
              expires_at: float | None, receipt: int | None = None) -> tuple[Delivery, str]:
    """The delivery outcome / next action after ``attempts`` transmissions. ``receipt`` is the type 6 result or None."""
    if p.mode != VD_ACK:
        return Delivery.NOT_APPLICABLE, p.reason
    if receipt in (0, 1):
        return Delivery.RECEIPT_RECEIVED, "receipt ok" if receipt == 0 else "receipt: duplicate (already shown there)"
    if receipt == 2:
        return Delivery.REJECTED, "the station rejected the message"
    if transmitted_at is None:
        return Delivery.AWAITING_RECEIPT, "not transmitted yet"
    if now - transmitted_at < policy.ack_timeout_s:
        return Delivery.AWAITING_RECEIPT, f"waiting {policy.ack_timeout_s - (now - transmitted_at):.0f} s more"
    if attempts >= policy.max_attempts:
        return Delivery.RECEIPT_MISSING, f"no receipt after {attempts} tries"
    if expires_at is not None and now >= expires_at:
        return Delivery.RECEIPT_MISSING, "expired before a receipt arrived"
    return Delivery.RETRY_DUE, f"no receipt after {attempts} tries: retry with the same id through the full TX gate"


WORDING = {   # Telegram / UI wording (never "delivered" for a transmission alone)
    Delivery.NOT_APPLICABLE: "sent, no receipt mechanism",
    Delivery.AWAITING_RECEIPT: "sent, waiting for a receipt",
    Delivery.RECEIPT_RECEIVED: "sent, receipt received",
    Delivery.REJECTED: "sent, rejected by the station",
    Delivery.RECEIPT_MISSING: "sent, receipt missing",
    Delivery.RETRY_DUE: "sent, receipt missing, retrying",
}
