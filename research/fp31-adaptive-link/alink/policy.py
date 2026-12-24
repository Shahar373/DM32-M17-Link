# SPDX-License-Identifier: MIT
"""Who sends in which mode. One object per station; it knows only what its own receiver heard and the reports that arrived.

A receiver judges a turn by its *channel* errors, not by its lost frames: the re-encoded frame shows how many channel bits were wrong, and a small
table turns that count into the chance that a frame of any other mode would have been lost at the same place (same symbols, same sync). No probing."""
from __future__ import annotations

import dataclasses

ORDER = ("LR16", "LR", "HD")                    # most robust first


@dataclasses.dataclass
class Heard:
    """What a receiver knows after a turn of the peer's."""
    mode: str
    header: bool                                # opened by the header; else the start was missed and its length is unknown
    ended: bool                                 # the end of the turn was heard
    loss: dict                                  # mode -> share of frames it would have lost, from the channel errors
    gap: int                                    # longest hole in frames
    at: float
    rssi: float = 0.                            # mean received C/N0; only the "rssi" counterexample uses it


@dataclasses.dataclass
class Report:
    want: str
    at: float                                   # when the evidence was gathered
    seq: int = 0


@dataclasses.dataclass
class Params:
    modes: tuple = ("LR", "HD")                 # what it chooses from, most robust first; the first is the control mode
    up_turns: int = 2                           # clean turns in a row before the next mode is asked for
    clean: float = .03                          # predicted loss in that next mode which counts as clean
    bad: float = .10                            # predicted loss that ends a mode, at once
    dwell_s: float = 10.                        # shortest time between two upward changes of what is asked for
    stale_s: float = 45.                        # a report, or evidence, older than this is worth nothing
    hybrid_turns: int = 2                       # C: turns the two directions must differ before they part


class Judge:
    """The receiving half: turns -> the mode wanted for the peer's direction."""

    def __init__(self, p):
        self.p, self.want, self.good, self.at, self.changed, self.seq = p, p.modes[0], 0, None, -1e9, 0

    def heard(self, h: Heard):
        p, m = self.p, self.p.modes
        if self.at is not None and h.at - self.at > p.stale_s:
            self.want, self.good = m[0], 0
        i = m.index(self.want)
        holes = h.gap >= 5 or not h.header or not h.ended
        if i and (h.loss[self.want] > p.bad or holes):
            j = max((k for k in range(i) if h.loss[m[k]] <= p.bad), default=0)
            self.want, self.changed, self.good = m[j], h.at, 0
        elif i + 1 < len(m) and not holes and h.loss[m[i + 1]] <= p.clean:
            self.good += 1
            if self.good >= p.up_turns and h.at - self.changed >= p.dwell_s:
                self.want, self.changed, self.good = m[i + 1], h.at, 0
        else:
            self.good = 0
        self.at, self.seq = h.at, (self.seq + 1) & 3

    def report(self, now):
        if self.at is None or now - self.at > self.p.stale_s:
            return None                         # nothing fresh to say: the peer must not take silence for approval
        return Report(self.want, self.at, self.seq)


class Fixed:
    def __init__(self, mode, p=None):
        self.mode = mode

    def choose(self, now):
        return self.mode

    def heard(self, h): pass
    def report(self, now): return None
    def take(self, r, now): pass


class Directional:
    """B: my mode is what the peer last asked for, while that is fresh."""

    def __init__(self, p):
        self.p, self.j, self.r = p, Judge(p), None

    def heard(self, h): self.j.heard(h)
    def report(self, now): return self.j.report(now)

    def take(self, r, now):
        if r.want in self.p.modes:
            self.r = r

    def fresh(self, now):
        # the radios share no clock: the age of evidence is the time since its report came, plus at most one turn
        return self.r is not None and now - self.r.at <= self.p.stale_s

    def choose(self, now):
        return self.r.want if self.fresh(now) else self.p.modes[0]


class Symmetric(Directional):
    """A: one mode for both, the more robust of what either receiver wants."""

    def choose(self, now):
        mine = self.j.report(now)
        return min(super().choose(now), mine.want if mine else self.p.modes[0], key=ORDER.index)


class Hybrid(Directional):
    """C: common mode until the directions have differed for some turns, then each its own."""

    def __init__(self, p):
        super().__init__(p)
        self.differ = 0

    def take(self, r, now):
        super().take(r, now)
        mine = self.j.report(now)
        self.differ = self.differ + 1 if mine and mine.want != r.want else 0

    def choose(self, now):
        own = super().choose(now)
        mine = self.j.report(now)
        if self.differ >= self.p.hybrid_turns:
            return own
        return min(own, mine.want if mine else self.p.modes[0], key=ORDER.index)


class OwnSignal:
    """Counterexample, not a candidate: picks its own mode from what it receives, as if the channel were the same both ways."""

    def __init__(self, p):
        self.p, self.last = p, None

    def heard(self, h): self.last = h
    def report(self, now): return None
    def take(self, r, now): pass

    def choose(self, now):
        ok = self.last is not None and now - self.last.at <= self.p.stale_s and self.last.rssi > 47.5
        return "HD" if ok else self.p.modes[0]


ADAPTIVE = {"A symmetric": Symmetric, "B directional": Directional, "C hybrid": Hybrid, "own signal only": OwnSignal}
FIXED = {"fixed HD": "HD", "fixed Standard": "STD", "fixed strong-code 3200": "C32", "fixed long range": "LR", "fixed Codec2 1600": "LR16"}
