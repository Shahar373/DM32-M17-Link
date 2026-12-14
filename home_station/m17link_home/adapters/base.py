# SPDX-License-Identifier: MIT
"""Normalized records and forwarding states shared by every adapter.

Forwarding states (Telegram), as evidence allows and never inferred from the presence of a local message:
  not_configured  forwarding is off for this receiver
  filtered        the producing service's policy refused it (source not on the allow-list, label not LIVE ...)
  pending         queued in the producing service, no attempt finished yet
  retrying        an attempt failed; the producing service will try again
  uncertain       an attempt timed out: Telegram may or may not have the message
  forwarded       Telegram's API accepted it (not proof that anyone read it)
  failed          the producing service gave up, or stopped with it still queued
  interrupted     the producing service stopped unexpectedly (crash, power cut) with it queued: NOT retried
                  automatically by anyone, because that could send it twice
"""
from __future__ import annotations

FWD_NOT_CONFIGURED, FWD_FILTERED, FWD_PENDING, FWD_RETRYING = "not_configured", "filtered", "pending", "retrying"
FWD_UNCERTAIN, FWD_FORWARDED, FWD_FAILED, FWD_INTERRUPTED = "uncertain", "forwarded", "failed", "interrupted"
FWD_STATES = (FWD_NOT_CONFIGURED, FWD_FILTERED, FWD_PENDING, FWD_RETRYING, FWD_UNCERTAIN, FWD_FORWARDED, FWD_FAILED,
              FWD_INTERRUPTED)
FWD_FINAL = {FWD_NOT_CONFIGURED, FWD_FILTERED, FWD_FORWARDED, FWD_FAILED, FWD_INTERRUPTED}
# a later report never moves a message back down this order (events can arrive out of order across polls)
FWD_RANK = {FWD_NOT_CONFIGURED: 0, FWD_PENDING: 1, FWD_RETRYING: 2, FWD_UNCERTAIN: 3, FWD_FAILED: 4,
            FWD_INTERRUPTED: 4, FWD_FILTERED: 5, FWD_FORWARDED: 5}

LABELS = ("LIVE", "REPLAY", "SYNTHETIC", "SIMULATED")

# receiver statuses shown on the dashboard (the SDR receiver's own, plus the worker's)
RX_NOT_RUNNING, RX_NOT_RESPONDING, RX_UNKNOWN = "NOT_RUNNING", "NOT_RESPONDING", "UNKNOWN"


class Adapter:
    """poll() returns (records, cursor); the caller stores both in one transaction and then calls commit(cursor)."""
    name = "none"
    kind = "none"

    def poll(self) -> tuple[list[dict], dict]:
        return [], {}

    def commit(self, cursor: dict) -> None:
        pass

    def status(self) -> dict:
        return {"status": RX_NOT_RUNNING, "adapter": self.name, "detail": "no receiver adapter configured"}

    def telegram(self) -> dict:
        return {"configured": False, "state": "TELEGRAM_DISABLED"}

    def close(self) -> None:
        pass
