# SPDX-License-Identifier: MIT
"""Stopping the RADIO, not only the Gateway (finding GW-13).

The Gateway's own gate says what the Gateway may still hand over. A DM32 that was armed for the Gateway keeps its permission until it is told
otherwise (or 30 s pass without a computer), and what was handed over before may still wait inside it for a clear channel. So every closing of the
gate (disarm, inhibit, a lapsed arming, the end of an autonomous session, the watchdog, an orderly stop of the service) becomes ONE request here, and
the pump thread carries it out:

1. what the radio does not have yet is dropped: waiting HD bursts, speech of an HD LIVE call, messages in the SDK's outbox;
2. TX_DISARM, or ABORT when one transmission was cancelled and the permission stays;
3. GET_STATUS, because only the radio can say that it is no longer armed.

``confirmed`` means that the radio answered (2) and that (3) says so. Anything else is ``unconfirmed`` and stays owed: it is sent again, and after a
lost connection it is the first thing the radio hears, before anything else is written. Nothing is handed over while a stop is owed.

The line rule holds for a stop as well: nothing is written while the radio is handing a reception to us (its data line is the PTT line, line.py).
Until the reception ends the record says ``pending``, with the reason."""
from __future__ import annotations

import threading
import time

PENDING, CONFIRMED, UNCONFIRMED, NOT_CONNECTED = "pending", "confirmed", "unconfirmed", "not_connected"
RETRY_S = (0.3, 1.0, 2.0, 5.0)
TAKEN_BACK, MAY_STILL_GO = "taken_back", "may_still_go"      # what became of a packet that the radio already had
WAITS_IN_RADIO_S = 6.0           # a packet waits at most 5 s for a clear channel inside the radio


class RadioStop:
    """The request that is owed, and what became of the last one. ``ask`` is called from any thread, the rest by the pump."""

    def __init__(self, clock=time.monotonic, wall=time.time):
        self.clock, self.wall = clock, wall
        self._lock = threading.Lock()
        self.owed = ""                           # "", "abort" or "disarm"
        self.count = 0                           # requests so far: a long transmission compares it with the count at its start
        self.next = 0.0
        self.record: dict | None = None
        self._asked = 0.0

    def ask(self, kind: str, reason: str, by: str = "", connected: bool = True) -> dict:
        with self._lock:
            self.count += 1
            r = self.record
            if self.owed and r:                  # not carried out yet: one request, the stronger of the two
                if kind == "disarm" and self.owed == "abort":
                    r.update(kind=kind, reason=reason)
                self.owed = r["kind"]
                r["by"] = r["by"] or by
            else:
                self.owed, self._asked = kind, self.clock()
                self.record = r = {"id": self.count, "kind": kind, "reason": reason, "by": by, "state": PENDING if connected else NOT_CONNECTED, "detail": "",
                                   "why": "" if connected else "not_connected", "asked_at": self.wall(), "ended_at": None, "after_s": None, "attempts": 0,
                                   "link_lost": not connected, "packet": "none", "packet_until": None}
            self.next = 0.0
            return dict(r)

    def snapshot(self) -> dict | None:
        with self._lock:
            return dict(self.record) if self.record else None

    def set(self, state: str, why: str, detail: str = "", *, tried: bool = False) -> bool:
        """Not confirmed (yet). -> True when that is news."""
        with self._lock:
            r = self.record
            if r is None:
                return False
            if tried:
                r["attempts"] += 1
                self.next = self.clock() + RETRY_S[min(r["attempts"], len(RETRY_S)) - 1]
            if why == "not_connected":
                r["link_lost"] = True
                state = UNCONFIRMED if r["attempts"] else state
            news = (r["state"], r["why"]) != (state, why)
            r.update(state=state, why=why, detail=detail)
            return news

    def confirm(self, kind: str, packet: str, packet_until: float | None) -> None:
        with self._lock:
            r = self.record
            r["attempts"] += 1
            r.update(packet=packet, packet_until=packet_until)
            if self.owed != kind:                # an ABORT was answered, and meanwhile the permission is to go as well
                return
            self.owed = ""
            r.update(state=CONFIRMED, why="", detail="", ended_at=self.wall(), after_s=round(self.clock() - self._asked, 2))
