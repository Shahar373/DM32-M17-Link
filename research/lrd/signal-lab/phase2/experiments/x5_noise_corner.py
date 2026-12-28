#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Plain noise, no signal: how well does the laboratory's notch fit (analyse.highpass) find a high-pass (coupling capacitor, or an AFC that follows noise)?
Recordings as S1's cable allows: single 5 s, twenty of 5 s, one of 60 s, one of 300 s. REALISTIC SIMULATION. -> results/noise_corner.csv"""
import time

import numpy as np

from base import run, save, show
from lrdlab import analyse as A, path as P

SETS = {"1 of 5 s": (1, 5), "20 of 5 s": (20, 5), "1 of 60 s": (1, 60), "1 of 300 s": (1, 300)}
RUNS, FOUND = 24, 12.


def job(a):
    name, hp, afc, seed = a
    n, sec = SETS[name]
    parts = []
    for i in range(n):
        r = np.random.default_rng([seed, i, int(hp * 1e3), int(afc), sec])
        parts.append(P.receive(P.noise(sec + 1, r), P.Hw(up=4, hp_hz=0 if afc else hp, afc_hz=hp if afc else 0), r)[4000:4000 + sec * 8000] / 5.85)
    h = A.highpass(parts)
    return (name, hp, afc), (h["corner_hz"], h["low_hz"], h["high_hz"], h["evidence"])


if __name__ == "__main__":
    t, acc, rows = time.time(), {}, []
    J = [(n, hp, False, s) for s in range(RUNS) for n in SETS for hp in (0., .03, .1, .3, 1.)] + [(n, hp, True, s) for s in range(RUNS) for n in ("20 of 5 s", "1 of 60 s") for hp in (.1, 1.)]
    for k, v in run(job, J, 2):
        acc.setdefault(k, []).append(v)
    for (n, hp, afc), v in sorted(acc.items()):
        v = np.array(v)
        rows.append(dict(recordings=n, true_corner_hz=hp or "none", what="AFC" if afc else "capacitor" if hp else "nothing", runs=len(v), found=float((v[:, 3] >= FOUND).mean()), hint=float((v[:, 3] >= 6).mean()), corner_median_hz=float(np.median(v[:, 0])), corner_10=float(np.percentile(v[:, 0], 10)),
                         corner_90=float(np.percentile(v[:, 0], 90)), upper_limit_median_hz=float(np.median(v[:, 2])), true_inside_range=float(((v[:, 1] <= hp * 1.05) & (hp <= v[:, 2])).mean()) if hp else np.nan))
    save("noise_corner", rows, t, seeds=f"0..{RUNS - 1}")
    show(rows)
