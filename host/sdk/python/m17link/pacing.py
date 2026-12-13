# SPDX-License-Identifier: MIT
"""Host pacing for M17 stream frames (CR-001).

The DM32 firmware queues host stream frames in a small ring (8 frames, RADIO_M17_HOST_STREAM_FRAMES) and its modem
pulls one frame every 40 ms once the ring holds 2 frames. When the ring is empty at a slot, the radio sends a frame of
zeros (hs_underruns, not visible over KISS) and the datagram's end-to-end CRC fails. When the host writes faster than
the ring drains, frames are dropped (dropped_host_frames).

The SDK used to sleep 40 ms *after* each write. Every sleep overshoots a little (scheduler granularity, CPU load,
the write itself), and the overshoot accumulates: 1 ms per frame is 240 ms over a maximum datagram, enough to empty
the ring. ``StreamPacer`` replaces that with:

* absolute deadlines on a monotonic clock: frame i is due at ``t0 + max(0, i - lead) * interval``; lateness in one
  frame does not shift the next one;
* a bounded initial lead (default 3 frames written at once) that keeps a few frames in the ring as a buffer against
  host stalls;
* bounded catch-up: after a stall the pacer writes the frames that are due, but never lets its estimate of the ring
  depth exceed ``ring_frames - 1``; a stall longer than the buffer can cover (the radio must already have zero-filled)
  re-bases the schedule instead of bursting, and is reported (``stalls_beyond_buffer``);
* metrics for every frame (write time, lateness, estimated ring depth).

The firmware also stops a burst after 80 ms without a host frame (M17_TNC_UNDERRUN_MS, counted as `underruns`).
That watchdog, not the ring, bounds the host stall a transfer survives: about 80 ms minus the time since the last
write. A lead therefore protects against ring starvation from accumulated lateness and jitter; it cannot carry a
transfer through a long stall. With a lead of 2 or more, a long stall ends in a watchdog stop that the host can see
over KISS, instead of silent zero-fill.

The ring-depth estimate is a host-side model of the firmware (start at 2 frames, preamble + LSF lead-in, one frame per
slot). It is an estimate, not radio telemetry: CR-003 asks the firmware for the real zero-fill counter.

``LegacyRelativePacer`` keeps the previous algorithm for regression tests and before/after benchmarks only.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

FRAME_S = 0.040
RING_FRAMES = 8            # RADIO_M17_HOST_STREAM_FRAMES
START_FRAMES = 2           # the modem starts once the ring holds this many frames
LEAD_IN_SLOTS = 2          # preamble + LSF on air before the first data frame
DEFAULT_LEAD = 3


@dataclass
class PacerStats:
    frames: int = 0
    lead: int = 0
    interval: float = FRAME_S
    started: float = 0.0                 # monotonic time of the LSF write
    write_times: list = field(default_factory=list)   # seconds since `started`, one per frame
    lateness: list = field(default_factory=list)      # seconds after the frame's deadline (>= 0)
    max_lateness_s: float = 0.0
    final_drift_s: float = 0.0           # last frame's write time minus its deadline
    min_depth: int | None = None         # estimated ring depth right after each write
    max_depth: int = 0
    max_catchup: int = 0                 # most frames written in one wake-up
    stalls_beyond_buffer: int = 0        # host stalls longer than the ring could cover (zero-fill expected)
    est_zero_fill: int = 0               # estimated zero-filled slots (model; real count needs CR-003)
    rebase_s: float = 0.0                # total schedule shift caused by those stalls
    cancelled: bool = False
    est_air_end: float = 0.0             # monotonic estimate of the end of the radio's transmission
    duration_s: float = 0.0              # LSF write to last frame write

    def summary(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.__dict__.items()
                if k not in ("write_times", "lateness")}


class StreamPacer:
    """Writes stream frames on absolute deadlines. Not thread-safe; one instance per transmission.

    write(frame) does the I/O; cancelled() is polled between frames and during waits; clock/sleep are injectable so
    simulations run this exact code on a manual clock.
    """

    def __init__(self, write: Callable[[bytes], None], lead: int = DEFAULT_LEAD, interval: float = FRAME_S,
                 ring_frames: int = RING_FRAMES, start_frames: int = START_FRAMES, lead_in_slots: int = LEAD_IN_SLOTS,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 cancelled: Callable[[], bool] = lambda: False, max_wait_slice: float = 0.010):
        if lead < 0:
            raise ValueError("lead must be >= 0")
        if lead > ring_frames - 3:
            # lead >= ring - 2 fills the ring before the modem starts; the host must then stay silent through the
            # lead-in and the firmware's 80 ms watchdog stops the burst (tools/benchmark/pacing_sweep.py: 0/N)
            raise ValueError(f"lead {lead} too large for a {ring_frames}-frame ring (max {ring_frames - 3})")
        self.write, self.lead, self.interval = write, lead, interval
        self.ring, self.start_frames, self.lead_in = ring_frames, start_frames, lead_in_slots
        self.clock, self.sleep, self.cancelled = clock, sleep, cancelled
        self.slice = max_wait_slice
        self.stats = PacerStats(lead=lead, interval=interval)
        self._air_start: float | None = None   # estimated time of the first data slot
        self._written = 0

    # ---- the firmware model -------------------------------------------------------------------------------------
    def _consumed(self, now: float) -> int:
        """Estimated frames the radio has pulled (real or zero-filled slots) by `now`."""
        if self._air_start is None or now < self._air_start:
            return 0
        return int((now - self._air_start) / self.interval) + 1

    def depth(self, now: float) -> int:
        return self._written - min(self._written, self._consumed(now) - self.stats.est_zero_fill)

    # ---- sending ---------------------------------------------------------------------------------------------------
    def start(self) -> None:
        """Call right after writing the stream's LSF."""
        self.stats.started = self.clock()
        self._t0 = self.stats.started

    def _due(self, i: int) -> float:
        return self._t0 + max(0, i - self.lead) * self.interval

    def _wait_until(self, t: float) -> bool:
        while True:
            if self.cancelled():
                return False
            left = t - self.clock()
            if left <= 1e-6:                     # due (float rounding must not cause a zero-length sleep loop)
                return True
            self.sleep(min(left, self.slice) if self.slice else left)

    def run(self, frames: list[bytes], on_frame: Callable[[int], None] | None = None) -> int:
        """Write all frames. Returns frames written (fewer when cancelled)."""
        if not hasattr(self, "_t0"):
            self.start()
        st = self.stats
        n = len(frames)
        i = 0
        while i < n:
            if not self._wait_until(self._due(i)):
                st.cancelled = True
                break
            now = self.clock()
            # a stall longer than the buffer: the radio has (by the model) run out and zero-filled; re-base instead of
            # bursting the backlog into a ring that cannot hold it
            if self._air_start is not None:
                deficit = self._consumed(now) - st.est_zero_fill - self._written
                if deficit > 0:
                    st.stalls_beyond_buffer += 1
                    st.est_zero_fill += deficit
                    shift = (now - self._due(i)) - self.lead * self.interval
                    if shift > 0:
                        self._t0 += shift
                        st.rebase_s += shift
            burst = 0
            while i < n and self._due(i) <= now:
                if self.depth(now) >= self.ring - 1 and self._air_start is not None:
                    break                             # never overfill the ring, whatever the schedule says
                if self.cancelled():
                    st.cancelled = True
                    return self._finish(i)
                self.write(frames[i])
                t = self.clock()
                self._written += 1
                if self._air_start is None and self._written >= min(self.start_frames, n):
                    self._air_start = t + self.lead_in * self.interval
                late = max(0.0, t - self._due(i))
                st.write_times.append(t - st.started)
                st.lateness.append(late)
                st.max_lateness_s = max(st.max_lateness_s, late)
                d = self.depth(t)
                st.min_depth = d if st.min_depth is None else min(st.min_depth, d)
                st.max_depth = max(st.max_depth, d)
                burst += 1
                i += 1
                if on_frame:
                    on_frame(i)
            st.max_catchup = max(st.max_catchup, burst)
            if burst == 0 and i < n:
                # the ring is full by our estimate: wait for the radio's next slot (not a fixed 40 ms from now, which
                # would stretch the gap between writes towards the firmware's 80 ms host-silence watchdog)
                nxt = self._air_start + self._consumed(now) * self.interval if self._air_start else now + self.interval
                if not self._wait_until(max(nxt, now + 1e-3)):
                    st.cancelled = True
                    break
        return self._finish(i)

    def _finish(self, written: int) -> int:
        st = self.stats
        st.frames = written
        if written:
            last = st.started + st.write_times[-1]
            st.final_drift_s = max(0.0, last - self._due(written - 1))
            st.duration_s = st.write_times[-1]
            start = self._air_start if self._air_start is not None else last + self.lead_in * self.interval
            # each slot carries one frame (real or zero); the last frame airs in slot written + zero_fill - 1
            st.est_air_end = max(start + (written + st.est_zero_fill) * self.interval, last + self.interval)
        return written


class LegacyRelativePacer:
    """The SDK's pacing before CR-001 (write, then sleep 40 ms). Kept for regression tests and benchmarks only."""

    def __init__(self, write: Callable[[bytes], None], interval: float = FRAME_S,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 cancelled: Callable[[], bool] = lambda: False, **_):
        self.write, self.interval, self.clock, self.sleep, self.cancelled = write, interval, clock, sleep, cancelled
        self.stats = PacerStats(lead=0, interval=interval)

    def start(self) -> None:
        self.stats.started = self.clock()

    def run(self, frames: list[bytes], on_frame=None) -> int:
        if not self.stats.started:
            self.start()
        st = self.stats
        for i, f in enumerate(frames):
            if self.cancelled():
                st.cancelled = True
                break
            self.write(f)
            t = self.clock()
            st.write_times.append(t - st.started)
            due = st.started + i * self.interval
            st.lateness.append(max(0.0, t - due))
            st.max_lateness_s = max(st.max_lateness_s, st.lateness[-1])
            st.frames = i + 1
            if on_frame:
                on_frame(i + 1)
            self.sleep(self.interval)
        if st.frames:
            st.final_drift_s = st.lateness[-1]
            st.duration_s = st.write_times[-1]
            st.est_air_end = st.started + st.write_times[-1] + 3 * self.interval
        return st.frames
