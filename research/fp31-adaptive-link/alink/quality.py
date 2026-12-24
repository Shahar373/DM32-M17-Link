# SPDX-License-Identifier: MIT
"""What a second of speech is worth, as a curve that can be replaced: q(mode, share of frames lost in that second), 0 to 1.
A curve file (curves/*.json) says what it is. kind:
  "hypothetical"    somebody's assumption, to see what would follow
  "machine"         a speech recogniser's word score
  "pilot"           one or a few listeners: exploratory, not a basis for a decision
  "measured_human"  the formal word test with enough listeners (docs/HEBREW_WORD_TEST_V2.md)
Every result carries the kind along. A policy's result is kept as time per mode and loss (results/quality_time.csv), so that a new curve needs no new simulation."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import numpy as np

from . import HERE, linkmodel as L, policy as X

KINDS = ("hypothetical", "machine", "pilot", "measured_human")
MODES = ("HD", "LR", "LR16")
BINS = np.arange(L.FPS + 1) / L.FPS             # a second holds 25 frames


@dataclasses.dataclass(frozen=True)
class Curve:
    name: str
    kind: str
    source: str
    points: dict                                # mode -> [[loss, value], ...]; straight lines between, 0 from ZERO on unless a point says otherwise
    assumed: tuple = ()                         # what was not measured

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"{self.name}: kind must be one of {KINDS}")
        for m, p in self.points.items():
            x, y = np.array(p, float).T
            if x[0] != 0 or (np.diff(x) <= 0).any() or y.min() < 0 or y.max() > 1:
                raise ValueError(f"{self.name}/{m}: losses must rise from 0, values lie in 0..1")

    def q(self, mode, loss=BINS):
        x, y = np.array(self.points[mode], float).T
        if x[-1] < ZERO:
            x, y = np.append(x, ZERO), np.append(y, 0.)
        return np.interp(loss, x, y)

    def table(self):
        return np.stack([self.q(m) for m in MODES])


ZERO = .5


def load(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return Curve(d["name"], d["kind"], d["source"], d["points"], tuple(d.get("assumed", ())))


def all_curves():
    return [load(p) for p in sorted((HERE / "curves").glob("*.json"))]


CODEC = {"HD": "imbe_4400", "LR": "mbe_2400", "LR16": "codec2_1600"}


def from_wordtest(analysis, name="Hebrew word test", min_listeners=10):
    """The result file of `python -m s5lab.formal analyse` -> a curve. Few listeners make it a "pilot", whatever the scores."""
    d = json.loads(Path(analysis).read_text(encoding="utf-8")) if not isinstance(analysis, dict) else analysis
    pts, assumed = {}, [f"value 0 from {ZERO:.0%} loss on, straight lines between the points"]
    for m, c in CODEC.items():
        p = []
        for cond, v in d["conditions"].items():
            codec, _, rest = cond.partition(" ")
            kind, _, rate = rest.partition("/")
            if codec == c and kind in ("none", "isolated") and v["words"]:
                p.append([float(rate), v["words"]["mean"]])
        if not p or min(p)[0] != 0:
            raise ValueError(f"no score without loss for {c}")
        pts[m] = sorted(p)
        if len(p) == 1:
            assumed.append(f"{c}: nothing measured with loss")
    enough = d["listeners"] >= min_listeners
    return Curve(name, "measured_human" if enough else "pilot", f"{d['listeners']} listeners", pts, tuple(assumed))


# ---------------------------------------------------------------- people at the switch: assumptions, not observations
class Manual:
    """No advice. A person who understands the peer badly twice in a row, or gets no reply twice, goes to long range and says so; the peer follows
    with chance `follow` a turn. After `back_s` somebody tries HD again."""

    def __init__(self, seed, follow=.8, back_s=180.):
        self.r, self.follow, self.back_s = np.random.default_rng([seed, 91]), follow, back_s
        self.mode, self.bad, self.alone, self.asked, self.at = "HD", 0, 0, False, 0.

    def _to(self, mode, now):
        if mode != self.mode:
            self.mode, self.at = mode, now
        self.bad = 0

    def heard(self, h):
        self.alone = 0
        self.bad = self.bad + 1 if h.loss[h.mode] > .25 or h.gap >= 25 else 0
        if self.bad >= 2:
            self._to("LR", h.at)

    def report(self, now):
        return X.Report(self.mode, now) if self.mode == "LR" and now - self.at < 45 else None

    def take(self, r, now):
        if r.want == "LR" and self.r.uniform() < self.follow:
            self._to("LR", now)

    def choose(self, now):
        self.alone += 1
        if self.alone >= 3 and self.mode == "HD":
            self._to("LR", now)
        elif self.mode == "LR" and now - self.at > self.back_s:
            self._to("HD", now)
            self.alone = 0
        return self.mode


class Assisted(X.Directional):
    """The advisor of B shows a mode, a person turns the switch: with chance `follow` at a press, and back to HD not within `rest_s` of the last change."""

    def __init__(self, p, seed, follow=.8, rest_s=30.):
        super().__init__(p)
        self.rng, self.follow, self.rest_s, self.mode, self.moved = np.random.default_rng([seed, 92]), follow, rest_s, p.modes[0], -1e9

    def choose(self, now):
        want = super().choose(now)
        if want != self.mode and self.rng.uniform() < self.follow and (want != "HD" or now - self.moved >= self.rest_s):
            self.mode, self.moved = want, now
        return self.mode


class HdFirst:
    """The same reports read the other way round: HD until the peer says that HD fails here, HD again after one clean turn. For a goal in which
    HD is worth more. Without a report the mode stays, and three presses without any reply lead to long range. follow = 1 is an automatic with
    this rule; it breaks AR-6 (no feedback -> the most robust mode) by design. Settings were set once and not tuned."""

    def __init__(self, seed, follow=.8):
        self.r, self.follow = np.random.default_rng([seed, 93]), follow
        self.j = X.Judge(X.Params(bad=.15, clean=.05, up_turns=1, stale_s=1e9))
        self.j.want = self.mode = self.want = "HD"
        self.alone = 0

    def heard(self, h):
        self.alone = 0
        self.j.heard(h)

    def report(self, now):
        return self.j.report(now)

    def take(self, r, now):
        self.want = r.want

    def choose(self, now):
        self.alone += 1
        if self.alone > 3:
            self.want = "LR"
        if self.want != self.mode and self.r.uniform() < self.follow:
            self.mode = self.want
        return self.mode


def seconds(c, sent):
    """-> (modes, losses 0..25 of 25) seconds of talk; needs no curve."""
    out = np.zeros((len(MODES), L.FPS + 1))
    for i, m in sent:
        lost = (~c.got(i, m).ok).reshape(-1, L.FPS).sum(1)
        np.add.at(out[MODES.index(m)], lost, 1)
    return out


def best(c, table):
    """Per turn the mode with the highest value, outcome known: the bound for any choice made at the press."""
    out = []
    for i in range(len(c.turns)):
        v = [(table[k][(~c.got(i, m).ok).reshape(-1, L.FPS).sum(1)].sum(), -k, m) for k, m in enumerate(MODES)]
        out.append((i, max(v)[2]))
    return out
