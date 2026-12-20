# SPDX-License-Identifier: MIT
"""Delivery model for reliable addressed messages: the pure decisions (SIMULATION only).

**Nothing here puts a packet on the air.** The packet contract is ``docs/protocol/RELIABLE_MESSAGING.md`` (PR #40; VD v1
unchanged: ACKREQ + DST text, type 6 ack); the code that uses these decisions is ``core/reliable.py`` and
``core/messages.py``. This module only decides *whether* a retry or a receipt wait is legitimate and *what to call the
outcome*, using the existing message states. It adds no wire format and no protocol.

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
REASON_BACKEND = "this radio path cannot carry the acknowledgement exchange"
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
    linear_window: bool = False             # contract section 5: after transmission n the window is n x ack_timeout_s


@dataclass(frozen=True)
class Plan:
    mode: str                               # PLAIN_SMS | VD_ACK
    reason: str
    retries: bool = True                    # False: asks for a receipt but never repeats the text (probe, or the radio owns it)
    owner: str = "gateway"                  # who repeats an unanswered text: "gateway" | "radio" | "none" (single owner)
    probe: bool = False                     # the station's capability is unknown: this transmission is the question


def plan(policy: Policy, *, dst: str, text: str, backend_can_ack: bool, peer_acks: str | None = None,
         retry_owner: str = "gateway", probe_unknown: bool = True) -> Plan:
    """How a message should be sent. Anything not clearly eligible stays a plain SMS (today's behaviour).

    ``peer_acks`` is the negotiated capability of the station: "yes" (an operator said so, or it acknowledged before),
    "no" (it never did), "unknown". ``None`` keeps the earlier rule (the station must be in ``policy.ack_capable``).
    ``retry_owner`` is the backend's: only "gateway" lets the Gateway repeat a text; "radio" means the firmware does,
    so the Gateway sends once and only listens."""
    d = (dst or "").upper()
    if not policy.enabled:
        return Plan(PLAIN_SMS, "reliable messaging is off")
    if d in ("", "@ALL") or d.startswith("@"):
        return Plan(PLAIN_SMS, "broadcast: no receipt mechanism, never retried")
    known = {s.upper() for s in policy.ack_capable}
    if peer_acks is None:
        peer_acks = "yes" if d in known else "no"
    elif d in known:
        peer_acks = "yes"
    if peer_acks == "no":
        return Plan(PLAIN_SMS, "station not marked ack-capable")
    if not backend_can_ack:
        return Plan(PLAIN_SMS, REASON_BACKEND)
    if len(text.encode("utf-8")) > VD_TEXT_MAX_BYTES:
        return Plan(PLAIN_SMS, f"text longer than {VD_TEXT_MAX_BYTES} bytes does not fit one VD message")
    if peer_acks == "unknown":
        if not probe_unknown:
            return Plan(PLAIN_SMS, "capability of the station unknown (probing is off)")
        return Plan(VD_ACK, "capability unknown: one probe, never repeated", retries=False, owner=retry_owner, probe=True)
    if retry_owner != "gateway":
        return Plan(VD_ACK, f"addressed to an ack-capable station; retries belong to the {retry_owner}", retries=False,
                    owner=retry_owner)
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
    window = policy.ack_timeout_s * (max(1, attempts) if policy.linear_window else 1)
    if now - transmitted_at < window:
        return Delivery.AWAITING_RECEIPT, f"waiting {window - (now - transmitted_at):.0f} s more"
    if not p.retries:
        return Delivery.RECEIPT_MISSING, ("no receipt: the text is not repeated by the gateway "
                                          f"({'probe' if p.probe else 'the ' + p.owner + ' owns the retries'})")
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
