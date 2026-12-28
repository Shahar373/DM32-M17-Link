#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""S1's modulations, S2's and FP3.1 on the same channel, receiver front, payload (448 bits; 100 Hebrew characters) and deadline (30 s, answer included).
Three thresholds are kept apart: the burst is found | the frame decodes when time and carrier are given | the sender knows it arrived.
  as sketched   S1's frame: 16 tones of sync, K = 7, rate 1/2, a 1.3 s answer, repeats inside 30 s
  S2's frame    the same modulation in one long burst with phase 2's coding: what is left is the difference of the modulations
HARDWARE-CONSTRAINED SIMULATION (steady signal; part fading: Rayleigh). usage: x7_compare.py [steady | parts | fading] -> results/compare_<part>.csv"""
import sys
import time

import numpy as np

import plans as Q
from base import run, save, show
from lrd import exchange as E, linear as N, modem as X, radio as R

RUNS = 80
P = [("s1-80", Q.s1(448, 80, 1), 32.5), ("s1-80x3", Q.s1(448, 80, 3), 31.), ("s1-50", Q.s1(448, 50, 1), 30.5), ("s1-50x2", Q.s1(448, 50, 2), 29.5), ("s1-80 long", Q.s1(448, 80, 1, True), 22.3), ("s1-50 long", Q.s1(448, 50, 1, True), 21.4),
     ("lrdm-30", Q.lrdm(448, 30, 30), 20.8), ("lrdm-60", Q.lrdm(448, 60, 30), 20.3), ("lrdl", Q.lrdl(448, 30), 30.3)]
OFF = (-1.6, -.6, .4, 1.4, 2.6)


def parts(a):
    """One burst: found (blind)? decoded with time and carrier given?"""
    i, c, seed = a
    _, p, _ = P[i]
    m, r = p.mode, np.random.default_rng([seed, i, int(c * 10)])
    info = r.integers(0, 2, m.k - 24).astype(np.uint8)
    u, tag = X.seal(info, 7), X.tag_of(7, 9)
    z = N.send(m, u, tag) if p.linear else X.send(X.tones_of(m, u, tag), m)
    f = float(r.uniform(-1000, 1000))
    y = R.Channel(c, cfo=f, drift=float(r.uniform(-1, 1)), ppm=float(r.uniform(-10, 10))).apply(z, r, .5, .3)
    x = R.dm32(y, phase=float(r.uniform()))
    if p.linear:
        a, b = N.listen(x, [m], [7]), N.listen(x, [m], [7], given=(m, .5, 0.))
    else:
        w = R.remod(x)
        a, b = X.listen(w, [m], [7], bits8=True), X.listen(w, [m], [7], bits8=True, given=(m, .5, f))
    ok = lambda e: any(v["info"] is not None and (v["info"] == info).all() for v in e)           # noqa: E731
    return i, c, (int(any(abs(v["t0"] - .5) < .1 for v in a)), int(ok(b)), int(ok(a)))


if __name__ == "__main__":
    for part in sys.argv[1:] or ["steady", "parts", "fading"]:
        t, rows = time.time(), []
        if part == "parts":
            jobs = [(i, round(P[i][2] + o, 1), s) for s in range(400_000, 400_000 + RUNS) for i in range(len(P)) if P[i][0] not in ("s1-80x3", "s1-50x2") for o in (-6., -4.5, -3., *OFF)]
            acc = {}
            for i, c, v in run(parts, jobs, 4):
                acc.setdefault(i, {}).setdefault(c, []).append(v)
            for i, d in sorted(acc.items()):
                lv, p = sorted(d), P[i][1]
                s = np.array([np.mean(d[c], 0) for c in lv])
                q = [Q.curve(lv, s[:, k], RUNS) for k in range(3)]
                rows.append(dict(plan=P[i][0], what=p.name, burst_s=p.mode.airtime, found_90_dbhz=q[0][0], decoded_when_given_90_dbhz=q[1][0], found_and_decoded_90_dbhz=q[2][0], lo=q[2][1], hi=q[2][2], runs_a_level=RUNS,
                                 shares=" ".join(f"{c:g}:{a:.2f}/{b:.2f}/{g:.2f}" for c, (a, b, g) in zip(lv, s))))
        else:
            fd = [0.] if part == "steady" else [1., 10., 36.]
            up = {0.: 0., 1.: 3.6, 10.: 3.2, 36.: 5.}
            points = [((n, f, round(c + up[f] + o, 1)), p, E.World(round(c + up[f] + o, 1), doppler=f)) for n, p, c in P for f in fd for o in (OFF if part == "steady" else (-2., 0., 2., 5., 12.))]
            res = Q.sweep(points, RUNS)
            for n, p, c in P:
                for f in fd:
                    lv = sorted(k[2] for k in res if k[:2] == (n, f))
                    s = [E.summary(res[n, f, x]) for x in lv]
                    a, lo, hi = Q.curve(lv, [v["confirmed"] for v in s], RUNS)
                    rows.append(dict(plan=n, what=p.name, rayleigh_doppler_hz=f, sender_airtime_s=p.tries * p.mode.airtime, whole_s=p.total_s, confirmed_90_dbhz=a, lo=lo, hi=hi, best_share=max(v["confirmed"] for v in s), latency_median_s=s[-1]["latency_median_s"],
                                     airtime_mean_at_threshold_s=float(np.interp(a, lv, [v["sender_airtime_mean_s"] for v in s])) if a == a else float("nan"), wrong=sum(v["wrong_accepted"] for v in s), false_confirms=sum(v["false_confirms"] for v in s),
                                     shares=" ".join(f"{x:g}:{v['confirmed']:.2f}" for x, v in zip(lv, s)), runs_a_level=RUNS))
        save(f"compare_{part}", rows, t, seeds="300000.. (steady, fading), 400000.. (parts)")
        show(rows)
