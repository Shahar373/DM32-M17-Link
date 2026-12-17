# SPDX-License-Identifier: MIT
"""The TX gate: whether the gateway may key a transmitter *now*. Every transmission asks it, every time.

Physical backends (pluto, split_sdr, dm32) transmit only when all of these hold:

1. ``radio.tx_enabled = true`` in the configuration file (default false);
2. an administrator armed TX at run time (dashboard or Telegram admin). Arming is held in memory only: it never
   survives a restart, so a gateway that reboots unattended comes back disarmed;
3. the arming has not lapsed: ``radio.arm_timeout_s`` (default 600 s) after the last transmission or arming;
4. no inhibit: the gateway's own inhibit switch (persisted, so an inhibit *does* survive a restart), the device's own
   inhibit when the backend can read it, and the hourly TX budgets: a number of transmissions and a number of seconds
   on air in any 60 minutes. The gateway stores every transmission and reloads the last hour at start-up
   (``load_history``), so a restart, or a restart loop, does not reset the budgets;
5. the device itself is ready (the DM32 needs its operator's "Host TX?" answer; the gateway never arms the radio).

The simulator never touches hardware; its transmissions are always allowed and are labelled simulated. A gate made
for the simulator refuses to be used with a physical backend (``bind``), so a configuration change that swaps the
backend cannot inherit an "always allowed" gate.
"""
from __future__ import annotations

import collections
import time
from dataclasses import dataclass


@dataclass
class GateDecision:
    allowed: bool
    reason: str = ""          # machine code: tx_disabled | not_armed | arm_expired | inhibited | device_inhibited |
    #                           budget | airtime_budget | device_not_ready | ""
    detail: str = ""

    def to_dict(self) -> dict:
        return {"allowed": self.allowed, "reason": self.reason, "detail": self.detail}


class TxGate:
    def __init__(self, physical: bool, tx_enabled: bool, arm_timeout_s: float, max_tx_per_hour: int,
                 inhibited: bool = False, clock=time.monotonic, max_airtime_s_per_hour: float = 3600.0):
        self.physical = physical
        self.tx_enabled = tx_enabled
        self.arm_timeout_s = arm_timeout_s
        self.max_tx_per_hour = max_tx_per_hour
        self.max_airtime_s_per_hour = max_airtime_s_per_hour
        self.inhibited = inhibited
        self._clock = clock
        self._armed_at: float | None = None
        self._last_activity: float = 0.0
        self.armed_by = ""
        self._history: collections.deque[tuple[float, float]] = collections.deque()   # (clock, airtime_s)

    # ---- operator actions -------------------------------------------------------------------------------------
    def arm(self, by: str) -> GateDecision:
        if not self.physical:
            return GateDecision(True, "", "simulator: no arming needed")
        if not self.tx_enabled:
            return GateDecision(False, "tx_disabled", "radio.tx_enabled is false in the configuration")
        if self.inhibited:
            return GateDecision(False, "inhibited", "clear the TX inhibit first")
        now = self._clock()
        self._armed_at = now
        self._last_activity = now
        self.armed_by = by
        return GateDecision(True)

    def disarm(self) -> None:
        self._armed_at = None
        self.armed_by = ""

    def set_inhibit(self, on: bool) -> None:
        self.inhibited = on
        if on:
            self.disarm()

    def note_tx(self, airtime_s: float = 0.0) -> None:
        now = self._clock()
        self._last_activity = now
        self._history.append((now, max(0.0, float(airtime_s))))

    def load_history(self, items: list[tuple[float, float]]) -> int:
        """Earlier transmissions as (seconds ago, airtime_s), e.g. from the database after a restart. They count
        against the budgets only; they never re-arm or extend an arming."""
        now = self._clock()
        old = sorted(((now - max(0.0, ago), max(0.0, a)) for ago, a in items if ago < 3600), key=lambda x: x[0])
        self._history = collections.deque(sorted([*old, *self._history], key=lambda x: x[0]))
        return len(old)

    # ---- state ----------------------------------------------------------------------------------------------
    @property
    def armed(self) -> bool:
        if not self.physical:
            return True
        if self._armed_at is None:
            return False
        if self._clock() - self._last_activity > self.arm_timeout_s:
            self.disarm()
            return False
        return True

    def arm_remaining_s(self) -> float | None:
        if not self.physical or self._armed_at is None:
            return None
        return max(0.0, self.arm_timeout_s - (self._clock() - self._last_activity))

    def _trim(self) -> None:
        cut = self._clock() - 3600
        while self._history and self._history[0][0] < cut:
            self._history.popleft()

    def tx_last_hour(self) -> int:
        self._trim()
        return len(self._history)

    def airtime_last_hour(self) -> float:
        self._trim()
        return sum(a for _, a in self._history)

    def headroom(self, reserve: float) -> tuple[bool, str]:
        """Whether normal (not urgent) traffic may still use the budgets when ``reserve`` (0..0.5) of each is kept
        for urgent messages. The gate's own check still applies on top."""
        if reserve <= 0:
            return True, ""
        n_cap = self.max_tx_per_hour * (1 - reserve)
        a_cap = self.max_airtime_s_per_hour * (1 - reserve)
        if self.tx_last_hour() >= n_cap:
            return False, f"{self.tx_last_hour()} of {self.max_tx_per_hour} transmissions used; the rest is kept " \
                          "for urgent messages"
        if self.airtime_last_hour() >= a_cap:
            return False, f"{self.airtime_last_hour():.0f} of {self.max_airtime_s_per_hour:.0f} s on air used; " \
                          "the rest is kept for urgent messages"
        return True, ""

    def check(self, device_inhibited: bool | None = None, device_ready: tuple[bool, str] = (True, "")) \
            -> GateDecision:
        if self.inhibited:
            return GateDecision(False, "inhibited", "the gateway's TX inhibit is on")
        if device_inhibited:
            return GateDecision(False, "device_inhibited", "the radio reports its own TX inhibit")
        if self.tx_last_hour() >= self.max_tx_per_hour:
            return GateDecision(False, "budget", f"{self.max_tx_per_hour} transmissions in the last hour")
        if self.airtime_last_hour() >= self.max_airtime_s_per_hour:
            return GateDecision(False, "airtime_budget",
                                f"{self.airtime_last_hour():.0f} s on air in the last hour "
                                f"(limit {self.max_airtime_s_per_hour:.0f} s)")
        if not self.physical:
            return GateDecision(True, "", "simulated")
        if not self.tx_enabled:
            return GateDecision(False, "tx_disabled", "radio.tx_enabled is false in the configuration")
        was = self._armed_at is not None
        if not self.armed:
            return GateDecision(False, "arm_expired" if was else "not_armed",
                                "an administrator must arm TX" if not was else "the TX arming lapsed")
        ok, why = device_ready
        if not ok:
            return GateDecision(False, "device_not_ready", why)
        return GateDecision(True)

    def to_dict(self) -> dict:
        return {"physical": self.physical, "tx_enabled": self.tx_enabled, "armed": self.armed,
                "armed_by": self.armed_by if self.armed else "", "arm_remaining_s": self.arm_remaining_s(),
                "inhibited": self.inhibited, "tx_last_hour": self.tx_last_hour(),
                "max_tx_per_hour": self.max_tx_per_hour,
                "airtime_last_hour_s": round(self.airtime_last_hour(), 1),
                "max_airtime_s_per_hour": self.max_airtime_s_per_hour}
