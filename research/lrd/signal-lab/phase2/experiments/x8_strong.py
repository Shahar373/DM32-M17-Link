#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Does anything break when the signal is strong, or changes from weak to strong? A receiver tuned for weak signals can fail there: noise estimates run dry, soft values saturate.
  strong    whole exchanges at 30 to 100 dB-Hz, no fading, and with +-900 Hz and drift
  changing  the level jumps inside the exchange; the profile multiplies a base level 1 dB above the threshold
  before    another transmission (ordinary 4FSK or a bare carrier) stands on the channel 40 dB stronger until just before the burst
HARDWARE-CONSTRAINED SIMULATION. -> results/strong_<part>.csv"""
import dataclasses
import sys
import time

import numpy as np

import plans as Q
from base import run, save, show
from lrd import exchange as E, linear as N, modem as X, radio as R, units as U

PLANS = [("LRD-M 30 ms, 27 s", Q.lrdm(448, 30, 27), 21.4), ("LRD-M 60 ms, 27 s", Q.lrdm(448, 60, 27), 21.6), ("LRD-M 30 ms, 30 s", Q.lrdm(448, 30, 30), 20.8), ("LRD-M 60 ms, 30 s", Q.lrdm(448, 60, 30), 20.3), ("LRD-M 60 ms position, 30 s", Q.lrdm(96, 60, 30), 16.9),
         ("LRD-M 20 ms, 20 s", Q.lrdm(448, 20, 20), 23.), ("LRD-L, 30 s", Q.lrdl(448, 30), 30.3), ("LRD-L, 27 s", Q.lrdl(448, 27), 30.8)]


def ramp(t, at, width=.02):
    return .5 * (1 + np.tanh((t - at) / width))


PROFILES = {"strong first, weak from 3 s": lambda t: 1 + 99 * (1 - ramp(t, 3)), "weak first, strong from 10 s": lambda t: 1 + 99 * ramp(t, 10), "+40 dB for 2 s, twice": lambda t: 1 + 99 * (ramp(t, 6) - ramp(t, 8) + ramp(t, 15) - ramp(t, 17)),
            "+40 dB, back and forth every second": lambda t: 1 + 99 * (np.sin(np.pi * t) > 0), "gone for 1 s, twice": lambda t: 1 - .999 * (ramp(t, 7) - ramp(t, 8) + ramp(t, 16) - ramp(t, 17)),
            "+60 dB to -0 dB, falling evenly": lambda t: 10 ** (3 * np.clip(1 - t / 26, 0, 1)), "answer 40 dB stronger": lambda t: 1 + 99 * ramp(t, 26.3 * 1)}


def changing(a):
    i, name, up, seed = a
    _, p, c = PLANS[i]
    old = E.shadow

    def shadow(w, seconds, r):
        t = np.arange(int(seconds * 2000)) / 2000
        return PROFILES[name](t).astype(complex), 2000
    E.shadow = shadow
    try:
        return (i, name), E.exchange(p, E.World(c + up, doppler=1e-9), [seed, i], "linear" if p.linear else "remod")
    finally:
        E.shadow = old


def before(a):
    i, kind, gap, seed = a
    _, p, c = PLANS[i]
    m, r = p.mode, np.random.default_rng([seed, i])
    info = r.integers(0, 2, m.k - 24).astype(np.uint8)
    u, tag = X.seal(info, 7), X.tag_of(7, 9)
    z = N.send(m, u, tag) if p.linear else X.send(X.tones_of(m, u, tag), m)
    n, big = int(4 * R.FS), 100.
    o = np.ones(n, complex) if kind == "carrier" else R.chip_tx(r.choice([-3., -1., 1., 3.], n * R.SYM // R.FS + 2), 2400.)[:n]
    s = np.concatenate([big * o * np.exp(2j * np.pi * 400 * np.arange(n) / R.FS), np.zeros(int(gap * R.FS)), z])
    y = R.Channel(c + 1.5, cfo=float(r.uniform(-900, 900))).apply(s, r, .3, .3)
    x = R.dm32(y, phase=float(r.uniform()))
    e = N.listen(x, [m], [7]) if p.linear else X.listen(R.remod(x), [m], [7], bits8=True)
    return (i, kind, gap), (int(any(v["info"] is not None and (v["info"] == info).all() for v in e)), int(any(v["info"] is not None and not (v["info"] == info).all() for v in e)))


def strong(a):
    i, c, seed = a
    p = PLANS[i][1]
    return (i, c), E.exchange(p, E.World(c, cfo=900., drift=2., ppm=10.), [seed, i, int(c)], "linear" if p.linear else "remod")


if __name__ == "__main__":
    for part in sys.argv[1:] or ["strong", "changing", "before"]:
        t, acc, rows = time.time(), {}, []
        if part == "strong":
            jobs, f, n = [(i, c, s) for s in range(500_000, 500_030) for i in range(len(PLANS)) for c in (30., 40., 50., 60., 80., 100.) if c > PLANS[i][2] + 2], strong, 30
        elif part == "changing":
            jobs, f, n = [(i, k, 1.5, s) for s in range(510_000, 510_030) for i in range(len(PLANS)) for k in PROFILES], changing, 30
        else:
            jobs, f, n = [(i, k, g, s) for s in range(520_000, 520_030) for i in range(len(PLANS)) for k in ("4FSK", "carrier") for g in (.05, .5, 2.)], before, 30
        for k, v in run(f, jobs, 2):
            acc.setdefault(k, []).append(v)
        for k, v in sorted(acc.items(), key=str):
            i = k[0]
            if part == "before":
                rows.append(dict(plan=PLANS[i][0], cn0_dbhz=PLANS[i][2] + 1.5, before=k[1], gap_s=k[2], runs=len(v), decoded=float(np.mean([x[0] for x in v])), wrong=sum(x[1] for x in v)))
            else:
                s = E.summary(v)
                rows.append(dict(plan=PLANS[i][0], **(dict(cn0_dbhz=k[1]) if part == "strong" else dict(profile=k[1], base_cn0_dbhz=PLANS[i][2] + 1.5)), runs=len(v), confirmed=s["confirmed"], delivered=s["delivered"], found=s["first_try_found"], wrong=s["wrong_accepted"], false_confirms=s["false_confirms"]))
        save(f"strong_{part}", rows, t, runs=n)
        show([r for r in rows if r.get("confirmed", r.get("decoded")) < 1] or [dict(all="every run succeeded")])
