#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Two wishes of the firmware side, priced in dB: the K = 7 code the radio already has instead of K = 9, and a carrier that pauses now and then so that the operator's PTT key can be read
(while the radio sends it reads no key). Whole exchange, 100 Hebrew characters, 30 s, steady signal. HARDWARE-CONSTRAINED SIMULATION. -> results/options.csv
The pause simply falls on some tones; the receiver is not told. "steps": the carrier comes back up to +-5 Hz elsewhere, as a synthesiser that locks anew might."""
import dataclasses
import time

import numpy as np

import plans as Q
from base import run, save, show
from lrd import exchange as E, fec

RUNS, PAUSE = 48, .09
CODE = {"K = 9, rate 1/3": fec.K9_3, "K = 7, rate 1/2 (in the firmware)": fec.K7, "K = 7, rate 1/3": fec.K7_3}
WAYS = [("K = 9, rate 1/3", 0, 0), ("K = 7, rate 1/2 (in the firmware)", 0, 0), ("K = 7, rate 1/3", 0, 0), ("K = 9, rate 1/3", 5., 0), ("K = 9, rate 1/3", 2.5, 0), ("K = 9, rate 1/3", 2.5, 5.), ("K = 7, rate 1/2 (in the firmware)", 2.5, 5.)]


def plan(ms, code):
    p = Q.lrdm(448, ms, 30)
    m = dataclasses.replace(p.mode, gens=CODE[code])
    return dataclasses.replace(p, mode=m, formats=(m,))


def job(a):
    (ms, code, every, step), c, seed = a
    old = E.shadow

    def shadow(w, seconds, r):
        t = np.arange(int(seconds * 2000)) / 2000
        k = (t // every).astype(int)
        f = np.random.default_rng([seed, 77]).uniform(-step, step, k.max() + 1) * (np.arange(k.max() + 1) > 0)
        return ((t % every > PAUSE) | (k == 0)) * np.exp(2j * np.pi * np.cumsum(f[k]) / 2000), 2000
    if every:
        E.shadow = shadow
    try:
        return (a[0], c), E.exchange(plan(ms, code), E.World(c, doppler=1e-9 if every else 0.), [seed, int(round(c * 10))], "remod")
    finally:
        E.shadow = old


def runner(todo):
    out = {}
    for k, v in run(job, [(k, c, s) for s in range(700_000, 700_000 + RUNS) for k, c in todo], 2):
        out.setdefault(k, []).append(v)
    return out


if __name__ == "__main__":
    t, rows = time.time(), []
    ok = lambda v: E.summary(v)["confirmed"]          # noqa: E731
    for (ms, code, every, step), h in Q.bracket({(ms, *w): (20.6 if ms == 30 else 20.3) + (.4 if "7" in w[0] else 0) for ms in (30, 60) for w in WAYS}, runner, RUNS, share=ok).items():
        x, lo, hi = Q.curve(list(h), [ok(v) for v in h.values()], RUNS)
        rows.append(dict(tone_ms=ms, code=code, pause_every_s=every, pause_ms=PAUSE * 1e3 if every else 0, carrier_step_hz=step, runs=RUNS, confirmed_90_dbhz=x, lo=lo, hi=hi, wrong=sum(E.summary(v)["wrong_accepted"] for v in h.values()),
                         shares=" ".join(f"{c}:{ok(v):.2f}" for c, v in h.items())))
    save("options", rows, t, runs=RUNS)
    show(rows)
