# SPDX-License-Identifier: MIT
"""Adaptive profile choice, EXPERIMENTAL (SIMULATION only). One controller per direction; it only chooses the next burst's profile.

It never keys the radio: probing happens on bursts the operator's traffic needs anyway. Evidence is delivery (ACK bitmaps) and decoder
corrections; signal strength alone can lower a profile but never raise it. Unknown stations, versions or codecs get the control mode."""
from __future__ import annotations

import dataclasses
import math

CONTROL = 0


@dataclasses.dataclass(frozen=True)
class Profile:
    id: int
    name: str
    payload_bps: int
    need_db: float              # C/N0 (dB-Hz) for 10 % frame loss, from results/data_fer.json


@dataclasses.dataclass
class Report:
    """What the far end measured on the last burst (carried in ACK and control headers); None = not measured."""
    sent: int = 0
    lost: int = 0
    cn0_db: float | None = None          # from the decoder's error count, calibrated by the same table; not the RSSI
    rssi_dbm: float | None = None
    channel_corrections: float | None = None


class Controller:
    UP_MARGIN, UP_GOOD, DOWN_LOSS, UP_LOSS, STALE_S, FAIL_FALLBACK = 3.0, 3, .30, .05, 60.0, 2

    def __init__(self, profiles, own_caps, manual=None):
        self.p, self.own, self.manual = sorted(profiles, key=lambda p: p.id), set(own_caps) | {CONTROL}, manual
        self.peer, self.version_ok = {CONTROL}, False
        self.cur, self.good, self.fails, self.last, self.barred = CONTROL, 0, 0, -math.inf, {}
        self.changes = 0

    def capabilities(self, caps, version, my_version=1):
        """From the peer's header or control answer. A different version leaves only the control mode."""
        self.version_ok = version == my_version
        self.peer = (set(caps) | {CONTROL}) if self.version_ok else {CONTROL}
        self._set(self._cap(self.cur))

    def allowed(self):
        return [p.id for p in self.p if p.id in self.own and p.id in self.peer]

    def _cap(self, i):
        return max(x for x in self.allowed() if x <= i)

    def _set(self, i):
        if i != self.cur:
            self.cur, self.good, self.changes = i, 0, self.changes + 1

    def _down(self, now, to=None):
        """Leaving a profile bars it for a growing time, so two profiles cannot be swapped back and forth."""
        n = self.barred.get(self.cur, (0, 0))[1] + 1
        self.barred[self.cur] = (now + min(20.0 * 2 ** (n - 1), 320.0), n)
        self._set(to if to is not None else max([x for x in self.allowed() if x < self.cur], default=CONTROL))

    def choose(self, now):
        """The profile for the next burst."""
        if self.manual is not None:
            return self._cap(self.manual)        # manual never exceeds what both ends can do
        if now - self.last > self.STALE_S:
            self._set(CONTROL)
        return self.cur

    def no_answer(self, now):
        self.fails += 1
        self.good = 0
        if self.fails >= self.FAIL_FALLBACK:
            self._down(now, CONTROL)
        elif self.cur != CONTROL:
            self._down(now)

    def report(self, r: Report, now):
        self.last, self.fails = now, 0
        if not r.sent:
            return
        loss = r.lost / r.sent
        if loss > self.DOWN_LOSS and self.cur != CONTROL:
            return self._down(now)
        up = [p for p in self.p if p.id in self.allowed() and p.id > self.cur]
        if not up:
            self.good = min(self.good + 1, 99)
            return
        n = up[0]
        # both are needed: delivery without loss, and a measured margin. An RSSI without a measured C/N0 is never enough
        ok = loss <= self.UP_LOSS and r.cn0_db is not None and r.cn0_db >= n.need_db + self.UP_MARGIN
        self.good = self.good + 1 if ok else 0
        if self.good >= self.UP_GOOD and now >= self.barred.get(n.id, (0, 0))[0]:
            self._set(n.id)
