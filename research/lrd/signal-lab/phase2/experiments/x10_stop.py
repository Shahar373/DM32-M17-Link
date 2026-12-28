#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Whole messages (100 Hebrew characters) through a discriminator that stops at +-300 or 100 kHz, simulated finely enough (3 MHz; phase 1's 768 kHz was not): where do they still decode?
And LRD-L, whose receiver does not rebuild the phase. HARDWARE-CONSTRAINED SIMULATION, one burst, no answer. -> results/stop_messages.csv"""
import time

import numpy as np

import plans as Q
from base import run, save, show
from lrd import linear as N, modem as X, radio as R
from lrdlab import path as P

RUNS = 24
PL = {"LRD-M 30 ms": Q.lrdm(448, 30, 30), "LRD-M 60 ms": Q.lrdm(448, 60, 30), "LRD-L": Q.lrdl(448, 30)}
GUESS = {("LRD-M 30 ms", 300): 22.5, ("LRD-M 60 ms", 300): 23., ("LRD-M 30 ms", 100): 24.6, ("LRD-M 60 ms", 100): 26., ("LRD-L", 100): 30.2}


def job(a):
    (n, stop), c, seed = a
    p = PL[n]
    m, r = p.mode, np.random.default_rng([seed, len(n)])
    info = r.integers(0, 2, m.k - 24).astype(np.uint8)
    u, tag = X.seal(info, 7), X.tag_of(7, 9)
    z = N.send(m, u, tag) if p.linear else X.send(X.tones_of(m, u, tag), m)
    y = R.Channel(c, cfo=float(r.uniform(-900, 900)), drift=float(r.uniform(-1, 1)), ppm=float(r.uniform(-10, 10))).apply(z, r, .6, .4)
    x = P.receive(y, P.Hw(up=128, limit_hz=stop * 1e3), r)
    e = N.listen(x, [m], [7]) if p.linear else X.listen(R.remod(x), [m], [7], bits8=True)
    return (a[0], c), bool(any(v["info"] is not None and (v["info"] == info).all() for v in e))


if __name__ == "__main__":
    t = time.time()

    def runner(todo):
        out = {}
        for k, v in run(job, [(k, c, s) for s in range(RUNS) for k, c in todo], 1):
            out.setdefault(k, []).append(v)
        return out
    rows = []
    for (n, stop), h in Q.bracket(GUESS, runner, RUNS, (-.7, .3, 1.3), share=np.mean).items():
        lv = list(h)
        a, lo, hi = Q.curve(lv, [np.mean(h[c]) for c in lv], RUNS)
        rows.append(dict(plan=n, stops_at_khz=stop or "never", decoded_90_dbhz=a, lo=lo, hi=hi, runs_a_level=RUNS, shares=" ".join(f"{c:g}:{np.mean(h[c]):.2f}" for c in lv)))
    save("stop_messages", rows, t, seeds=f"0..{RUNS - 1}")
    show(rows)
