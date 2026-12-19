# SPDX-License-Identifier: MIT
"""Handheld-facing transfer model: what the operator sees and can do. Host reference for the radio UI (no UI toolkit
here; the strings are what a screen would draw). No file browser, no storage: one transfer in flight each way.

Operator needs (brief section 9): see the current transfer, understand a failure, cancel, and never be shown an
unsupported payload. Incoming messages are routed by `appmsg` target to their existing screens; anything else is
rejected with a reason and a counter.
"""
from __future__ import annotations

import dataclasses

from . import appmsg
from .reliability import FINAL, State

TEXT = {
    "en": {State.QUEUED: "Waiting", State.SENDING: "Sending", State.WAITING_ACK: "Waiting for reply",
           State.DELIVERED: "Delivered", State.SENT_UNCONFIRMED: "Sent (no reply expected)", State.FAILED: "Failed: no reply",
           State.REJECTED: "Refused by receiver", State.CANCELLED: "Cancelled", State.EXPIRED: "Expired"},
    "he": {State.QUEUED: "ממתין", State.SENDING: "שולח", State.WAITING_ACK: "ממתין לאישור",
           State.DELIVERED: "נמסר", State.SENT_UNCONFIRMED: "נשלח (ללא אישור)", State.FAILED: "נכשל: אין תשובה",
           State.REJECTED: "נדחה על ידי הצד השני", State.CANCELLED: "בוטל", State.EXPIRED: "פג תוקף"},
}
REJECT_TEXT = {
    "en": {"unknown_app": "Unsupported message type", "not_an_app_message": "Unsupported data",
           "too_large": "Too large for this radio", "busy": "Busy with another transfer"},
    "he": {"unknown_app": "סוג הודעה לא נתמך", "not_an_app_message": "מידע לא נתמך",
           "too_large": "גדול מדי עבור מכשיר זה", "busy": "תפוס בהעברה אחרת"},
}


@dataclasses.dataclass
class TransferView:
    ref: str
    direction: str
    peer: str
    what: str
    state: State
    done_frags: int
    total_frags: int
    attempts: int = 0
    reason: str = ""

    def line(self, lang: str = "en") -> str:
        pct = f" {100 * self.done_frags // max(self.total_frags, 1)}%" if self.state not in FINAL else ""
        arrow = ">" if self.direction == "out" else "<"
        return f"{arrow} {self.peer} {self.what} - {TEXT[lang][self.state]}{pct}"


class TransferScreen:
    """One outgoing and one incoming transfer at most; `cancel()` works at any time before a final state."""

    def __init__(self, max_incoming_bytes: int = 1024, lang: str = "en"):
        self.lang, self.max_in = lang, max_incoming_bytes
        self.out: TransferView | None = None
        self.inc: TransferView | None = None
        self.routed = {t: 0 for t in appmsg.TARGET.values()}
        self.rejected: dict[str, int] = {}
        self.history: list[TransferView] = []             # last 4 finished, RAM only, no storage

    def start_out(self, ref, peer, what, frags) -> bool:
        if self.out and self.out.state not in FINAL:
            self._reject("busy")
            return False
        self.out = TransferView(ref, "out", peer, what, State.QUEUED, 0, frags)
        return True

    def update_out(self, state: State, done: int | None = None, attempts: int | None = None) -> None:
        if self.out:
            self.out.state = state
            self.out.done_frags = self.out.done_frags if done is None else done
            self.out.attempts = self.out.attempts if attempts is None else attempts
            if state in FINAL:
                self._archive(self.out)

    def cancel(self) -> bool:
        """Operator cancels the outgoing transfer (the caller also calls ReliabilityPort.cancel and sends CANCEL)."""
        if self.out and self.out.state not in FINAL:
            self.update_out(State.CANCELLED)
            return True
        return False

    def on_incoming(self, payload: bytes, kind: int, peer: str) -> tuple[str | None, str]:
        """-> (screen target or None, text). Text kind 1 goes to the Messenger; binary kind 2 must be an app envelope."""
        if kind == 1:
            self.routed["messenger"] += 1
            return "messenger", "text"
        if kind != 2:
            return None, self._reject("not_an_app_message")
        if len(payload) > self.max_in:
            return None, self._reject("too_large")
        try:
            m = appmsg.decode(payload)
        except appmsg.Rejected as e:
            return None, self._reject(e.reason if e.reason in REJECT_TEXT["en"] else "not_an_app_message")
        self.routed[m.target] += 1
        return m.target, m.target

    def _reject(self, reason: str) -> str:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1
        return REJECT_TEXT[self.lang].get(reason, REJECT_TEXT[self.lang]["not_an_app_message"])

    def _archive(self, v: TransferView) -> None:
        self.history = (self.history + [v])[-4:]

    def status_lines(self) -> list[str]:
        return [v.line(self.lang) for v in (self.out, self.inc) if v]
