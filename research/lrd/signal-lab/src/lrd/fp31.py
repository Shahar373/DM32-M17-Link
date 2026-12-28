# SPDX-License-Identifier: MIT
"""Today's link as a yardstick: FP3.1's HD DATA at its strongest rate (MCS 1: 18-byte frames of 40 ms behind a doubled header, only missing frames sent
again), driven by results/fp31_curves.csv. Fading: the channel bit error rate is averaged over each frame and turned back into a level."""
from __future__ import annotations

import csv
import functools
from pathlib import Path

import numpy as np

from . import radio as R, units as U

RES = Path(__file__).resolve().parents[2] / "results"
FRAME_S, STEP_S, BYTES, ENVELOPE = .04, .005, 18, 10


def _rise(x):
    b = []
    for v in x:                                                         # nondecreasing fit
        b.append([v, 1])
        while len(b) > 1 and b[-2][0] > b[-1][0]:
            v2, n2 = b.pop()
            v1, n1 = b.pop()
            b.append([(v1 * n1 + v2 * n2) / (n1 + n2), n1 + n2])
    return np.concatenate([np.full(n, v) for v, n in b])


@functools.cache
def _curves(kind):
    with open(RES / "fp31_curves.csv") as f:
        t = np.array(sorted((float(r["cn0_dbhz"]), 1 - float(r["fer"]), float(r["channel_ber"]), float(r["frames"])) for r in csv.DictReader(f) if r["frame"] == kind))
    c, p, e, n = t.T
    p = np.clip(_rise(p), .25 / n, 1 - .25 / n)
    use = (c >= 40) & (c <= 48)                                         # below: straight on in logit, never better than one step's slope
    return c, np.log10(np.maximum(-_rise(-e), 1e-5)), c[use], np.log(p / (1 - p))[use]


def p_right(kind, c):
    """Chance that a frame at level c, dB-Hz, is right."""
    _, _, x, y = _curves(kind)
    c = np.asarray(c, float)
    g = np.interp(c, x, y)
    g = np.where(c < x[0], y[0] - 2. * (x[0] - c), np.where(c > x[-1], y[-1] + 1. * (c - x[-1]), g))
    return 1 / (1 + np.exp(-g))


def level(steps):
    """Levels in 5 ms steps (last axis: one frame) -> the steady level with the same bit error rate."""
    c, e, *_ = _curves("mcs1")
    b = np.log10(np.mean(10 ** np.interp(steps, c, e, left=np.log10(.4), right=-5), -1))
    return np.interp(-b, -e, c)


def mean_success(kind, cn0, doppler, seed=1, seconds=4000.):
    r = np.random.default_rng(seed)
    g = np.abs(R.fading(int(seconds / STEP_S), 1 / STEP_S, doppler, r)) ** 2
    n = 16 if kind == "header_x2" else 8
    return float(p_right(kind, level(cn0 + U.db(g[:g.size // n * n].reshape(-1, n) + 1e-9))).mean())


def exchange(ab, ba, size_bytes, r, tries=3, deadline=30., turn=.2, gap=.5, max_air=1e9):
    """ab, ba: levels there and back in 5 ms steps. -> delivered at, confirmed at (nan: not), airtime of the sender, tries used."""
    n = -(-(size_bytes + ENVELOPE) // BYTES)
    have, t, air, got = np.zeros(n, bool), 0., 0., np.nan

    def at(x, t, k):
        i = int(round(t / STEP_S))
        s = x[i:i + 8 * k]
        return np.full(k, -99.) if s.size < 8 * k else level(s.reshape(k, 8))
    k = 0
    while k < tries:
        todo = np.flatnonzero(~have) if not have.all() else np.arange(1)            # everything there but the answer lost: one frame asks again
        long = .12 + todo.size * FRAME_S
        if t + long + turn + .12 > deadline or air + long > max_air:
            break
        k += 1
        if r.uniform() < p_right("header_x2", at(ab, t + .04, 2).mean()):
            have[todo] |= r.uniform(size=todo.size) < p_right("mcs1", at(ab, t + .12, todo.size))
            heard = True
        else:
            heard = False
        t, air = t + long, air + long
        if have.all() and np.isnan(got):
            got = t
        t += turn + .12
        if heard and r.uniform() < p_right("header_x2", at(ba, t - .08, 2).mean()) and have.all():
            return got, t, air, k
        t += gap
    return got, np.nan, air, k
