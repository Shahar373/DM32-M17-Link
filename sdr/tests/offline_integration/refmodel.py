# SPDX-License-Identifier: MIT
"""Reference models used by the offline integration tests. TEST DOUBLES, NOT the Gateway or the reliable-messaging
implementation: they encode the *selected architecture* (single-frequency half duplex, listen before talk, addressed
acknowledgements, bounded retries, duplicate suppression) so the SDR layer's surfaces can be exercised end to end
without hardware. The real policy owners are the Gateway session (scheduling, G1 unknown-channel TX inhibition) and the
reliable-messaging session (retry/TTL/ACK). When their modules are importable the tests that name them run against
those; these doubles define what the SDR side promises (activity states, floor reliability, blanking, recovery)."""
from __future__ import annotations

import dataclasses

from m17link_sdr import activity


@dataclasses.dataclass
class Job:
    mid: int
    text: str
    deadline: float                      # signal time after which the job expires (queue TTL)
    max_attempts: int = 3
    attempts: int = 0
    state: str = "queued"                # queued | sent | acked | expired | failed
    log: list = dataclasses.field(default_factory=list)


class LbtScheduler:
    """Listen-before-talk gate. TX only when the activity detector reports IDLE with a reliable floor, a fresh measurement
    and a minimum quiet time. UNKNOWN is busy (G1). The gate never reads the channel any other way."""

    def __init__(self, det: activity.ActivityDetector, rx, *, quiet_s: float = 0.3):
        self.det, self.rx, self.quiet_s = det, rx, quiet_s
        self._idle_since: float | None = None

    def clear_to_talk(self, t: float) -> bool:
        rep = self.det.report()
        ok = (rep["state"] == activity.IDLE and not rep["busy"] and bool(self.rx.m.get("floor_reliable"))
              and (rep["measurement_age_s"] is not None and rep["measurement_age_s"] <= 2.0))
        if not ok:
            self._idle_since = None
            return False
        if self._idle_since is None:
            self._idle_since = t
        return t - self._idle_since >= self.quiet_s


class DuplicateWindow:
    """Receiver-side duplicate suppression: the same (src, wire id) inside the window is delivered once and re-ACKed."""

    def __init__(self, size: int = 8):
        self.size, self.seen = size, []

    def is_duplicate(self, key) -> bool:
        if key in self.seen:
            return True
        self.seen.append(key)
        del self.seen[:-self.size]
        return False
