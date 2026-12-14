# SPDX-License-Identifier: MIT
"""File and standard-input replay adapter (JSONL, one ``m17link.location.v1`` event per line).

``realtime=True`` reproduces the original spacing of the events (from ``received_time_utc``, or ``fix_time_utc``),
divided by ``speed``. The receive time is re-stamped at delivery unless ``keep_times`` is set; the fix time is
never changed. Events are re-labelled ``source = "file-replay"`` (the original goes into ``x-original-source``).
"""
from __future__ import annotations

import sys
import threading
import time
from typing import IO, Iterable

from ..timeutil import TimestampError, iso, now, parse_utc
from ..validation import parse_json_event
from .base import Sink

SOURCE = "file-replay"


class ReplayAdapter:
    name = SOURCE

    def __init__(self, stream: IO[str] | Iterable[str], realtime: bool = False, speed: float = 1.0,
                 keep_times: bool = False, batch: int = 200):
        self.stream = stream
        self.realtime = realtime
        self.speed = max(0.01, speed)
        self.keep_times = keep_times
        self.batch = batch
        self._stop = threading.Event()
        self.stats = {"lines": 0, "sent": 0, "bad_lines": 0}

    def stop(self) -> None:
        self._stop.set()

    def _when(self, ev: dict) -> float | None:
        for k in ("received_time_utc", "fix_time_utc"):
            try:
                if ev.get(k):
                    return parse_utc(ev[k])
            except TimestampError:
                pass
        return None

    def run(self, sink: Sink) -> dict:
        buf: list[dict] = []
        first_t = start_wall = None
        for line in self.stream:
            if self._stop.is_set():
                break
            self.stats["lines"] += 1
            if not line.strip():
                continue
            try:
                ev = parse_json_event(line)
            except (ValueError, RecursionError):
                self.stats["bad_lines"] += 1
                continue
            ev["x-original-source"] = ev.get("source") if isinstance(ev.get("source"), str) else None
            ev["source"] = SOURCE
            if self.realtime:
                t = self._when(ev)
                if t is not None:
                    if first_t is None:
                        first_t, start_wall = t, time.monotonic()
                    wait = (t - first_t) / self.speed - (time.monotonic() - start_wall)
                    if wait > 0:
                        if buf:
                            sink(buf)
                            self.stats["sent"] += len(buf)
                            buf = []
                        if self._stop.wait(wait):
                            break
            if not self.keep_times:
                ev["received_time_utc"] = iso(now())
            buf.append(ev)
            if len(buf) >= self.batch:
                sink(buf)
                self.stats["sent"] += len(buf)
                buf = []
        if buf:
            sink(buf)
            self.stats["sent"] += len(buf)
        return self.stats


def from_path(path: str, **kw) -> ReplayAdapter:
    if path == "-":
        return ReplayAdapter(sys.stdin, **kw)
    return ReplayAdapter(open(path, encoding="utf-8"), **kw)
