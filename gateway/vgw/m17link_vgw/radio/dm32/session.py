# SPDX-License-Identifier: MIT
"""Session and arming policy for a DM32 on the cable (firmware handoff: docs/post-rc1/GATEWAY_VOICE_HANDOFF.md §5-7,
SESSION_HOLD_AND_PTT_LINE.md §4; firmware PR #29/#36, HOST and SIMULATION verified there, HARDWARE_UNVERIFIED).

The conflict this resolves (three numbers that cannot all hold):

* the Phase 10 adapter (``m17link_gateway.radio``, not changed here) calls the status *stale* after ``STALE_S`` = 3 s and
  then reports ``armed`` = False, and the SDK polls GET_STATUS every 0.25 s;
* the line discipline (``line.py``) polls every 5-10 s while idle and not at all while the radio forwards a call, because
  the data line is the PTT line;
* the firmware keeps a session 30 s after the host's last frame (or longer with ``SESSION_HOLD``, bit 11) but **TX rights
  lapse at 30 s of host silence** and need the operator's confirmation again.

So the adapter's 3 s test would drop ``armed`` between every two idle polls and during every received call. This module
replaces it for the gateway's decision (the adapter is untouched) with the firmware's own rules:

* a status counts as current for arming for ``arm_status_max_age_s`` (> the idle interval, < the 30 s lapse);
* **no TX while a call is active** and until the line has been quiet again;
* **after 30 s without a host write, or after a restart, rights are lapsed** until a *newer* status shows ``armed`` again
  (the operator confirmed on the radio). A call longer than 30 s therefore always needs a fresh arm;
* after a call ends the host sends **one** keepalive soon (``post_call_poll``), inside the radio's 2 s window, instead of
  waiting for the next idle poll.

Pure logic, no I/O, so the fault-injection tests can drive it with a fake clock.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SessionPolicy:
    session_s: float = 30.0            # the radio's host-silence limit (m17link_port.h)
    arm_status_max_age_s: float = 15.0
    post_call_window_s: float = 2.0    # the radio holds the session this long after its last record
    has_hold: bool | None = None       # capability bit 11 (None = not read yet)


class SessionTracker:
    def __init__(self, policy: SessionPolicy | None = None):
        self.p = policy or SessionPolicy()
        self.lapsed = False
        self.lapsed_at: float | None = None
        self.lapse_reason = ""
        self.call_since: float | None = None
        self.call_last: float | None = None
        self.call_ended_at: float | None = None
        self.keepalive_pending = False
        self.lapses = 0
        self.calls = 0
        self.long_calls = 0
        self.keepalives_after_call = 0
        self.keepalive_late = 0
        self._last_status_at = 0.0
        self._restarts = 0

    # ---- inputs (monotonic seconds) ----------------------------------------------------------------------------
    def observe(self, now: float, *, last_write: float | None, last_unsolicited: float | None, quiet_s: float,
                status_at: float, status_armed: bool, restarts_seen: int = 0) -> None:
        """Called every pump tick with what the line recorded. ``quiet_s`` = quiet_resume + guard (line.py rule 1)."""
        # the radio talking on its own = a call (or an inbound message) in progress
        in_call = last_unsolicited is not None and now - last_unsolicited < quiet_s
        if in_call:
            if self.call_since is None or (self.call_last is not None and last_unsolicited - self.call_last > 1.0):
                self.call_since = last_unsolicited
                self.calls += 1
            self.call_last = last_unsolicited
            self.call_ended_at = None
        elif self.call_since is not None and self.call_ended_at is None:
            self.call_ended_at = now
            self.keepalive_pending = True
            if self.call_last is not None and self.call_last - self.call_since > self.p.session_s:
                self.long_calls += 1
        # a host write after the call end is the keepalive
        if self.keepalive_pending and self.call_ended_at is not None and last_write is not None \
                and last_write >= self.call_ended_at:
            self.keepalive_pending = False
            self.keepalives_after_call += 1
            if now - self.call_ended_at > self.p.post_call_window_s + 0.5:
                self.keepalive_late += 1
        # rights lapse: 30 s with no host write, or a radio restart
        if last_write is not None and now - last_write >= self.p.session_s and not self.lapsed:
            self._lapse(now, f"no host frame for {self.p.session_s:g} s")
        if restarts_seen != self._restarts:
            self._restarts = restarts_seen
            self._lapse(now, "the radio restarted")
        # ... until a status newer than the lapse shows the operator armed it again
        if self.lapsed and self.lapsed_at is not None and status_at > self.lapsed_at and status_armed:
            self.lapsed = False
            self.lapse_reason = ""
        self._last_status_at = status_at

    def _lapse(self, now: float, why: str) -> None:
        if not self.lapsed:
            self.lapses += 1
        self.lapsed, self.lapsed_at, self.lapse_reason = True, now, why

    # ---- decisions ---------------------------------------------------------------------------------------------
    def in_call(self, now: float, last_unsolicited: float | None, quiet_s: float) -> bool:
        return last_unsolicited is not None and now - last_unsolicited < quiet_s

    def armed(self, now: float, *, connected: bool, status_armed: bool, status_at: float, in_call: bool) -> tuple[bool, str]:
        if not connected:
            return False, "the DM32 is not connected"
        if in_call:
            return False, "a call is being received: no host TX until the line is quiet"
        if self.lapsed:
            return False, f"TX rights lapsed ({self.lapse_reason}): the radio operator must confirm Host TX again"
        if not status_armed:
            return False, "the radio is not armed"
        if now - status_at > self.p.arm_status_max_age_s:
            return False, f"no radio status for {now - status_at:.0f} s: arming not current"
        return True, ""

    def to_dict(self) -> dict:
        return {"has_hold": self.p.has_hold, "lapsed": self.lapsed, "lapse_reason": self.lapse_reason,
                "lapses": self.lapses, "calls_seen": self.calls, "long_calls": self.long_calls,
                "keepalive_pending": self.keepalive_pending, "keepalives_after_call": self.keepalives_after_call,
                "keepalive_late": self.keepalive_late, "arm_status_max_age_s": self.p.arm_status_max_age_s,
                "warning": ("" if self.p.has_hold is not False else
                            "this radio has no SESSION_HOLD (capability bit 11): a received call longer than 30 s "
                            "loses its tail; the gateway stays silent during calls and does not poll to prevent it")}
