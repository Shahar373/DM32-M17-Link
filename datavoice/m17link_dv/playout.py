# SPDX-License-Identifier: MIT
"""Bounded playout (jitter) buffer: the reference model of what the handheld may hold while a call plays.

Product rule (operator decision, RC2): the DM32 stores NO voice. It plays a received stream through a small ring of
a few 40 ms frames and discards each frame after it is played. `PlayoutBuffer` is that ring, with a hard capacity, so
a test can prove that memory stays constant however long the call is. Frame numbers are the 15-bit M17 stream frame
numbers (the top bit of the 16-bit field is the end-of-stream flag and is handled by the caller).

Policies (all counted, none silent):
  duplicate     a frame number already played or already held is dropped
  late          a frame number older than the play position is dropped (arrived after its slot)
  out of order  a frame ahead of the play position is held (up to `depth`) and played in order
  missing       when the play position's frame is absent and `depth` newer frames wait, the slot is declared lost
                (None is returned for concealment) and playback moves on: delay is bounded, never waits forever
  underrun      the buffer is empty at the play instant (caller concealed)
"""
from __future__ import annotations

import collections
import dataclasses

FN_MASK = 0x7FFF


@dataclasses.dataclass
class PlayoutStats:
    received: int = 0
    played: int = 0
    duplicates: int = 0
    late: int = 0
    reordered: int = 0
    lost: int = 0
    underruns: int = 0
    max_occupancy: int = 0
    resets: int = 0


class PlayoutBuffer:
    def __init__(self, depth: int = 3):
        """depth: frames held before playback may start and the most that may wait out of order (3 = 120 ms)."""
        if not 1 <= depth <= 8:
            raise ValueError("depth 1..8 (a handheld holds a few frames, never a recording)")
        self.depth = depth
        self._held: dict[int, bytes] = {}
        self._recent: collections.deque = collections.deque(maxlen=16)     # frame numbers just played or lost
        self._next: int | None = None
        self._started = False
        self.stats = PlayoutStats()
        self.capacity_bytes = depth * 16 * 2          # the hard RAM bound of this model

    def reset(self) -> None:
        self._held.clear()
        self._next, self._started = None, False
        self.stats.resets += 1

    @staticmethod
    def _ahead(a: int, b: int) -> int:
        """Frames from b to a on the 15-bit circle (0 = same)."""
        return (a - b) & FN_MASK

    def push(self, fn: int, payload: bytes) -> None:
        fn &= FN_MASK
        self.stats.received += 1
        if self._next is None:
            self._next = fn
        d = self._ahead(fn, self._next)
        if d >= 0x4000:                               # behind the play position
            if fn in self._recent:
                self.stats.duplicates += 1            # a copy of a frame already played
            else:
                self.stats.late += 1                  # its slot was already declared lost
            return
        if fn in self._held:
            self.stats.duplicates += 1
            return
        if d > 0 and self._held and fn < max(self._held, key=lambda k: self._ahead(k, self._next)):
            self.stats.reordered += 1
        if d >= self.depth * 4:                       # implausible jump: a new call or a lost sync, restart on it
            self._held.clear()
            self._next, self._started = fn, False
            self.stats.resets += 1
        self._held[fn] = payload
        self.stats.max_occupancy = max(self.stats.max_occupancy, len(self._held))

    def ready(self) -> bool:
        return self._started or len(self._held) >= self.depth

    def pop(self, flush: bool = False):
        """The next 40 ms slot: (fn, payload) played, (fn, None) for a lost slot, or None when nothing is due.
        With `flush` (end of stream) held frames are drained without waiting for more."""
        if self._next is None:
            return None
        if not self._started:
            if not (flush or len(self._held) >= self.depth):
                return None
            self._started = True
            if self._held:                              # begin at the oldest frame held
                self._next = min(self._held, key=lambda k: self._ahead(k, self._next))
        fn = self._next
        if fn in self._held:
            self._next = (fn + 1) & FN_MASK
            self.stats.played += 1
            self._recent.append(fn)
            return fn, self._held.pop(fn)
        if not self._held:
            if flush:
                return None
            self.stats.underruns += 1
            return None
        newer = sum(1 for k in self._held if 0 < self._ahead(k, fn) < 0x4000)
        if flush or newer >= self.depth:
            self._next = (fn + 1) & FN_MASK
            self.stats.lost += 1
            return fn, None
        return None

    def pop_paced(self):
        """Steady-state consumer for offline replays: one slot while at least `depth` frames are waiting, which is
        what a 40 ms clock does when the sender keeps up. Real time uses `pop()` on the clock instead."""
        if len(self._held) >= self.depth or (self._started and self._held and self._next not in self._held):
            return self.pop()
        return None

    def drain(self):
        while True:
            r = self.pop(flush=True)
            if r is None:
                return
            yield r
