# SPDX-License-Identifier: MIT
"""Host-only telemetry alerts (RC2.2, EXPERIMENTAL). Mock sinks only: nothing here sends a message anywhere.

Conditions (each configurable, each off when its threshold is None):

* ``stale_position``   - no new report from a station for ``stale_after_s`` (host receive time; the label says so)
* ``lost_fix``         - a station that had a valid fix now declares ``fix_valid = False``
* ``low_battery``      - declared battery below ``low_battery_pct`` (cleared above it + ``battery_hysteresis_pct``)
* ``fix_restored``     - a station that declared ``lost_fix`` reports a valid fix again (RC2.3 C3)
* ``link_restored``    - a report arrives after the station was stale (communication resumed; the silence before
                         it is NOT a confirmed disconnection: ``stale_position`` only says no report was received)
* ``distance``         - distance between two named stations above ``distance_m`` (cleared below it minus
                         ``distance_hysteresis_m``)

Anti-flooding: a condition alerts once when it becomes true and again only after it cleared (edge triggered);
the same (kind, station) is held for ``cooldown_s`` even if it toggles; and at most ``max_per_window`` alerts are
emitted per ``window_s`` across all stations (the rest are counted as ``suppressed``).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from .geo import distance_m
from .model import TelemetryRecord


@dataclass
class AlertConfig:
    stale_after_s: Optional[float] = 600.0
    low_battery_pct: Optional[float] = 20.0
    battery_hysteresis_pct: float = 5.0
    distance_pair: Optional[tuple] = None          # (station_a, station_b)
    distance_m: Optional[float] = None
    distance_hysteresis_m: float = 50.0
    cooldown_s: float = 300.0
    max_per_window: int = 10
    window_s: float = 600.0


@dataclass(frozen=True)
class Alert:
    kind: str
    station: str
    time: float
    detail: dict


@dataclass
class MockSink:
    """Collects alerts in memory. The only sink in this module."""
    alerts: list = field(default_factory=list)

    def __call__(self, a: Alert) -> None:
        self.alerts.append(a)


@dataclass
class AlertEngine:
    config: AlertConfig = field(default_factory=AlertConfig)
    sinks: list = field(default_factory=list)
    suppressed: int = 0
    _active: set = field(default_factory=set)
    _last: dict = field(default_factory=dict)       # (kind, station) -> time emitted
    _recent: deque = field(default_factory=deque)
    _latest: dict = field(default_factory=dict)     # station -> last record
    _had_fix: set = field(default_factory=set)

    def _emit(self, kind: str, station: str, now: float, **detail) -> None:
        k = (kind, station)
        if now - self._last.get(k, -1e18) < self.config.cooldown_s:
            self.suppressed += 1
            return
        while self._recent and now - self._recent[0] >= self.config.window_s:
            self._recent.popleft()
        if len(self._recent) >= self.config.max_per_window:
            self.suppressed += 1
            return
        self._recent.append(now)
        self._last[k] = now
        a = Alert(kind, station, now, detail)
        for s in self.sinks:
            s(a)

    def _set(self, kind: str, station: str, cond: bool, now: float, **detail) -> None:
        k = (kind, station)
        if cond and k not in self._active:
            self._active.add(k)
            self._emit(kind, station, now, **detail)
        elif not cond:
            self._active.discard(k)

    def observe(self, r: TelemetryRecord) -> None:
        c, st, now = self.config, r.station, r.received_time
        if ("stale_position", st) in self._active:
            self._active.discard(("stale_position", st))
            prev = self._latest.get(st)
            self._emit("link_restored", st, now, silent_s=None if prev is None else now - prev.received_time)
        self._latest[st] = r
        was_lost = ("lost_fix", st) in self._active
        if r.fix_valid is True:
            self._had_fix.add(st)
        if r.fix_valid is not None:     # a report without fix validity (e.g. device telemetry) changes nothing
            self._set("lost_fix", st, r.fix_valid is False and st in self._had_fix, now)
        if r.fix_valid is True and was_lost:
            self._active.discard(("lost_fix", st))
            self._emit("fix_restored", st, now)
        if c.low_battery_pct is not None and r.battery_pct is not None:
            k = ("low_battery", st)
            if r.battery_pct < c.low_battery_pct:
                self._set("low_battery", st, True, now, battery_pct=r.battery_pct)
            elif r.battery_pct >= c.low_battery_pct + c.battery_hysteresis_pct:
                self._active.discard(k)
        self._check_distance(now)

    def _check_distance(self, now: float) -> None:
        c = self.config
        if not c.distance_pair or c.distance_m is None:
            return
        a, b = (self._latest.get(s) for s in c.distance_pair)
        if not (a and b and a.usable_position and b.usable_position):
            return                                         # unknown distance: no alert, no clear
        d = distance_m(a.latitude, a.longitude, b.latitude, b.longitude)
        name = f"{c.distance_pair[0]}-{c.distance_pair[1]}"
        k = ("distance", name)
        if d > c.distance_m:
            self._set("distance", name, True, now, distance_m=round(d, 1))
        elif d < c.distance_m - c.distance_hysteresis_m:
            self._active.discard(k)

    # ---- persistence (RC2.3 C4): the engine's memory, so a restart neither repeats an active alert nor forgets one
    _STATE_FIELDS = ("latitude", "longitude", "fix_valid", "battery_pct")

    def to_state(self) -> dict:
        """JSON-able state: active conditions, last emission per (kind, station), the rate window, the stations that
        had a fix and each station's latest record (only the fields the conditions read)."""
        return {"v": 1, "suppressed": self.suppressed,
                "active": sorted([k, s] for k, s in self._active),
                "last": sorted([k, s, t] for (k, s), t in self._last.items()),
                "recent": list(self._recent), "had_fix": sorted(self._had_fix),
                "latest": {st: {"t": r.received_time, **{f: getattr(r, f) for f in self._STATE_FIELDS
                                                         if getattr(r, f) is not None}}
                           for st, r in self._latest.items()}}

    def load_state(self, s: dict) -> None:
        """Restore :meth:`to_state`. An unknown version is ignored (the engine starts empty, as before)."""
        from .model import make
        if not isinstance(s, dict) or s.get("v") != 1:
            return
        self.suppressed = int(s.get("suppressed", 0))
        self._active = {(k, st) for k, st in s.get("active", [])}
        self._last = {(k, st): float(t) for k, st, t in s.get("last", [])}
        self._recent = deque(float(t) for t in s.get("recent", []))
        self._had_fix = set(s.get("had_fix", []))
        self._latest = {}
        for st, v in (s.get("latest") or {}).items():
            v = dict(v)
            t = v.pop("t")
            self._latest[st] = make(st, t, **v)

    def tick(self, now: float) -> None:
        """Call periodically: checks staleness against the host clock."""
        c = self.config
        if c.stale_after_s is None:
            return
        for st, r in self._latest.items():
            age = now - r.received_time
            if age > c.stale_after_s:
                self._set("stale_position", st, True, now, report_age_s=round(age, 1), basis="received_time")
