# SPDX-License-Identifier: MIT
"""The contract between DATA ONLY transport (this session) and the shared reliability layer (Session 1).

This session invents no acknowledgement scheme. `ReliabilityPort` is the interface the transport expects from
whatever Session 1 delivers; `AplReliability` implements it over the EXISTING `m17link.apl.Endpoint`
(selective ACK, QUERY, CANCEL, resume, dedup window) so the contract is satisfiable today and testable.

Delivery levels are kept apart; a voice message never reaches the last two without evidence the system cannot get.
"""
from __future__ import annotations

import enum
from typing import Callable, Protocol


class Delivery(str, enum.Enum):
    """Strictly ordered; every level says what is KNOWN, not what is hoped."""
    GATEWAY_RECEIVED = "gateway_received"          # the Gateway has the Telegram audio
    SUBMITTED_TO_RADIO = "submitted_to_radio"      # handed to the radio backend (queued for the scheduler)
    TRANSMITTED = "transmitted"                    # the radio reports it keyed and finished (or IQ was sent)
    APP_DELIVERED = "app_delivered"                # a peer's application-layer ACK arrived (data only)
    PLAYED_ON_HANDHELD = "played_on_handheld"      # never produced for voice: the handheld sends no playback receipt


class State(str, enum.Enum):
    QUEUED = "queued"
    SENDING = "sending"
    WAITING_ACK = "waiting_ack"
    DELIVERED = "delivered"
    SENT_UNCONFIRMED = "sent_unconfirmed"          # unconfirmed mode, broadcasts, receive-only peers
    FAILED = "failed"                              # retry limit or expiry
    REJECTED = "rejected"                          # the receiver refused it (too big, kind not accepted)
    CANCELLED = "cancelled"
    EXPIRED = "expired"


FINAL = {State.DELIVERED, State.SENT_UNCONFIRMED, State.FAILED, State.REJECTED, State.CANCELLED, State.EXPIRED}


class ReliabilityPort(Protocol):
    """What the DATA ONLY transport needs (and Session 1 owns). Message identity = (source, id:u16); duplicate
    suppression is the receiver's, by that identity, within a window of at least 8 messages."""
    max_attempts: int            # retry limit; None = layer default
    ttl_s: float                 # expiry from enqueue

    def send(self, dst: str, payload: bytes, *, kind: int, confirmed: bool, ttl_s: float | None = None) -> str: ...
    def cancel(self, ref: str) -> bool: ...
    def state(self, ref: str) -> State: ...
    def progress(self, ref: str) -> float: ...
    def on_state(self, cb: Callable[[str, State], None]) -> None: ...


_APL_MAP = {"queued": State.QUEUED, "sending": State.SENDING, "waiting_ack": State.WAITING_ACK,
            "delivered": State.DELIVERED, "sent_unconfirmed": State.SENT_UNCONFIRMED, "failed": State.FAILED,
            "rejected": State.REJECTED, "cancelled": State.CANCELLED}


class AplReliability:
    """`ReliabilityPort` over `m17link.apl.Endpoint`. Thin on purpose."""

    def __init__(self, endpoint, max_attempts: int | None = None, ttl_s: float = 3600.0):
        self.ep, self.max_attempts, self.ttl_s = endpoint, max_attempts, ttl_s
        self._msgs: dict[str, object] = {}
        self._cbs: list = []

    def send(self, dst, payload, *, kind=2, confirmed=True, ttl_s=None) -> str:
        m = self.ep.send(dst, payload, kind=kind, confirmed=confirmed)
        ref = f"{m.id:04x}"
        self._msgs[ref] = m
        return ref

    def cancel(self, ref) -> bool:
        m = self._msgs.get(ref)
        if m is None or self.state(ref) in FINAL:
            return False
        m.cancel()
        return True

    def state(self, ref) -> State:
        return _APL_MAP.get(str(self._msgs[ref].state.value), State.SENDING)

    def progress(self, ref) -> float:
        return float(self._msgs[ref].progress)

    def on_state(self, cb) -> None:
        self._cbs.append(cb)


def voice_levels_reached(evidence: dict) -> Delivery | None:
    """Highest delivery level the evidence supports. `evidence` keys: received, submitted, transmitted. Never returns
    PLAYED_ON_HANDHELD: nothing in the system can observe it, and the UI must not claim it."""
    for key, level in (("transmitted", Delivery.TRANSMITTED), ("submitted", Delivery.SUBMITTED_TO_RADIO),
                       ("received", Delivery.GATEWAY_RECEIVED)):
        if evidence.get(key):
            return level
    return None
