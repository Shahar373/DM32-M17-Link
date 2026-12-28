#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Validation of the frozen proposal with seeds used nowhere else: the receiver as a DM32 would hold it in memory, every format open, whole exchanges.
HARDWARE-CONSTRAINED SIMULATION. usage: e12_final.py [part ...] -> results/final_<part>.csv"""
import sys
import time
from common import run, save
from lrd import exchange as E

FIRST, COUNT = 100_000, 200
P60, P30, L = E.radio_plans(60), E.radio_plans(30), {k: E.linear_plan(k) for k in (448, 96)}
PARTS = {
    "text": [(P60[448], E.World(c)) for c in (19., 20., 20.5, 21., 22.)] + [(P30[448], E.World(c)) for c in (20., 21., 22., 23.)],
    "position": [(P60[96], E.World(c)) for c in (15., 16., 16.5, 17., 18.)] + [(P30[96], E.World(c)) for c in (17., 18., 19., 20.)],
    "other_sizes": [(P60[k], E.World(c)) for k, cs in ((176, (17., 18., 19.)), (288, (18., 19., 20.))) for c in cs] + [(P30[576], E.World(c)) for c in (20., 21., 22., 23.)],
    "fading": [(P60[448], E.World(c, doppler=1.)) for c in (22., 25., 28., 31.)] + [(P30[448], E.World(c, doppler=10.)) for c in (22., 24., 26., 28.)] + [(P60[96], E.World(c, doppler=1.)) for c in (18., 21., 24., 27.)],
    "vehicle": [(L[448], E.World(c, doppler=36.)) for c in (28., 30., 32., 36., 45.)] + [(L[96], E.World(c, doppler=36.)) for c in (28., 30., 32., 36.)] + [(P30[448], E.World(c, doppler=36.)) for c in (30., 34., 38., 45.)],
    "fallback": [(L[448], E.World(c)) for c in (29., 30., 31., 32.)] + [(L[96], E.World(c)) for c in (27., 28., 29., 30.)] + [(L[448], E.World(c, doppler=10.)) for c in (31., 33., 35.)],
}


def job(a):
    i, seed = a
    p, w = POINTS[i]
    return i, E.exchange(p, w, [seed, i], "linear" if p.name.startswith("LRD-L") else "remod")


if __name__ == "__main__":
    for name in sys.argv[1:] or list(PARTS):
        t, POINTS, acc = time.time(), PARTS[name], {}
        n = COUNT if name in ("text", "position") else COUNT // 2
        for i, x in run(job, [(i, s) for s in range(FIRST, FIRST + n) for i in range(len(POINTS))], 2):
            acc.setdefault(i, []).append(x)
        rows = [dict(plan=p.name, information_bits=p.mode.k, cn0_dbhz=w.cn0, snr_12k5_db=w.cn0 - 40.97, rayleigh_doppler_hz=w.doppler, burst_s=p.mode.airtime, answer_s=p.answer_s, **E.summary(acc[i])) for i, (p, w) in enumerate(POINTS)]
        save(f"final_{name}", rows, t, seeds=f"{FIRST}..{FIRST + n - 1}")
        for r in rows:
            print(f"{r['plan']} k{r['information_bits']} {r['cn0_dbhz']} dB-Hz fd {r['rayleigh_doppler_hz']:g}: confirmed {r['confirmed']:.3f} [{r['confirmed_lo95']:.3f} {r['confirmed_hi95']:.3f}] delivered {r['delivered']:.3f} found {r['first_try_found']:.3f} wrong {r['wrong_accepted']} false {r['false_confirms']}", flush=True)
