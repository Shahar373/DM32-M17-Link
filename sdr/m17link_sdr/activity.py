# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Channel activity: what the SDR layer can say about the channel, with a confidence and an age.

States:
  UNKNOWN          no noise floor yet (start, retune, discontinuity), or no measurement for ``stale_s``
  IDLE             no energy above the floor in the channel window, and no M17 evidence, for longer than the hang
  ENERGY_DETECTED  energy in the channel window, not yet classified (the first ``classify_s`` of a burst)
  M17_DETECTED     M17 evidence: a sync burst while there is energy, or a validated frame (LSF CRC, packet CRC,
                   trusted stream frame) in the last ``m17_hang_s``
  OTHER_ACTIVITY   energy for longer than ``classify_s`` without any M17 sync burst (analogue FM, data, a carrier...)

The SDR layer reports; it does not decide. A failed M17 decode is *not* a clear channel: ``busy()`` is True for every
state except IDLE (UNKNOWN counts as busy), which is the conservative answer for listen-before-talk. The gateway's
scheduler keeps the authorisation and the timing decisions.

Time is signal time (input samples / rate) so recorded and synthetic IQ behave like live IQ; ``age_s`` is the wall
time since the last measurement.
"""
from __future__ import annotations

import time

UNKNOWN, IDLE, ENERGY, M17, OTHER = "UNKNOWN", "IDLE", "ENERGY_DETECTED", "M17_DETECTED", "OTHER_ACTIVITY"
STATES = (UNKNOWN, IDLE, ENERGY, M17, OTHER)


class ActivityDetector:
    def __init__(self, rate: float, *, classify_s: float = 0.25, hang_s: float = 0.3, m17_hang_s: float = 0.5,
                 stale_s: float = 2.0, min_energy_segments: int = 2, clock=time.time):
        self.min_energy_segments = max(1, int(min_energy_segments))
        self._hot_run = 0
        self._floor_ok = True
        self.rate = float(rate)
        self.classify_s, self.hang_s, self.m17_hang_s, self.stale_s = classify_s, hang_s, m17_hang_s, stale_s
        self.clock = clock
        self.state = UNKNOWN
        self.since_t = 0.0
        self.t = 0.0                      # signal time of the last segment
        self.wall = None                  # wall time of the last measurement
        self._energy_since: float | None = None
        self._last_energy: float | None = None
        self._last_sync: float | None = None
        self._last_valid: float | None = None
        self._segments = 0
        self._idle_run = 0
        self.transitions = 0
        self.history: list[tuple[float, str]] = []

    # ---- inputs ------------------------------------------------------------------------------------------------
    def attach(self, rx) -> "ActivityDetector":
        """Wire to a ModemReceiver: its spectral segments and its decoder events."""
        rx.segment_listeners.append(self.segment)
        prev = rx._user_event

        def ev(d, _prev=prev):
            self.event(d)
            if _prev:
                _prev(d)
        rx._user_event = ev
        self._rx = rx
        return self

    def segment(self, end_sample: int, energetic: bool, m: dict | None = None) -> None:
        self.t = end_sample / self.rate
        self.wall = self.clock()
        self._segments += 1
        self._floor_ok = bool((m or {}).get("floor_reliable", True))
        if not self._floor_ok:
            energetic = False                 # no evidence from a floor that cannot be trusted (it would linger for hang_s)
        self._hot_run = self._hot_run + 1 if energetic else 0
        if energetic and self._hot_run >= self.min_energy_segments:
            self._last_energy = self.t
            if self._energy_since is None:
                self._energy_since = self.t
            self._idle_run = 0
        elif energetic:
            pass                              # one isolated energetic segment: not yet evidence (noise tail)
        else:
            self._idle_run += 1
            if self._last_energy is None or self.t - self._last_energy > self.hang_s:
                self._energy_since = None
        self._update(warm=(m or {}).get("segments", self._segments) >= 8)

    def event(self, d: dict) -> None:
        ev = d.get("event")
        if ev == "sync" and self._energy_since is not None:
            self._last_sync = self.t
        elif ((ev == "lsf" and d.get("crc_ok")) or (ev == "packet" and d.get("crc_ok"))
              or (ev == "stream" and d.get("trusted"))):
            self._last_valid = self.t
        self._update(warm=True)

    def reset(self) -> None:
        """A discontinuity or retune: the floor and the evidence are gone."""
        self._energy_since = self._last_energy = self._last_sync = self._last_valid = None
        self._segments = self._idle_run = self._hot_run = 0
        self._set(UNKNOWN)

    # ---- state ----------------------------------------------------------------------------------------------------
    def _set(self, s: str) -> None:
        if s != self.state:
            self.state, self.since_t = s, self.t
            self.transitions += 1
            self.history.append((self.t, s))
            if len(self.history) > 256:
                del self.history[:128]

    def _update(self, warm: bool) -> None:
        t = self.t
        valid_recent = self._last_valid is not None and t - self._last_valid <= self.m17_hang_s
        sync_recent = self._last_sync is not None and t - self._last_sync <= self.m17_hang_s
        energy_now = self._energy_since is not None
        if valid_recent or (energy_now and sync_recent):
            self._set(M17)
        elif not getattr(self, "_floor_ok", True):
            # the reference cannot be trusted (gain step being relearned, too few clean bins, sides disagree)
            self._set(UNKNOWN)
        elif energy_now:
            if t - self._energy_since >= self.classify_s and not sync_recent:
                self._set(OTHER)
            elif self.state not in (OTHER,):
                self._set(ENERGY)
        elif not warm:
            self._set(UNKNOWN)
        else:
            self._set(IDLE)

    def busy(self) -> bool:
        return self.state != IDLE or self.age_s() > self.stale_s

    def age_s(self) -> float:
        return float("inf") if self.wall is None else max(0.0, self.clock() - self.wall)

    def confidence(self) -> float:
        """Heuristic 0..1: how settled the current state is (duration in it, and the evidence behind it)."""
        if self.state == UNKNOWN:
            return 0.0
        dur = max(0.0, self.t - self.since_t)
        if self.state == M17:
            return 1.0 if self._last_valid is not None and self.t - self._last_valid <= self.m17_hang_s else 0.8
        if self.state == IDLE:
            return round(min(1.0, 0.5 + dur / 2.0), 2)
        if self.state == OTHER:
            return round(min(1.0, 0.6 + dur / 2.0), 2)
        return 0.5

    def report(self) -> dict:
        age = self.age_s()
        state = UNKNOWN if age > self.stale_s else self.state
        return {"state": state, "busy": self.busy(), "confidence": self.confidence() if state != UNKNOWN else 0.0,
                "since_signal_s": round(max(0.0, self.t - self.since_t), 3),
                "measurement_age_s": None if age == float("inf") else round(age, 3),
                "signal_time_s": round(self.t, 3), "transitions": self.transitions}
