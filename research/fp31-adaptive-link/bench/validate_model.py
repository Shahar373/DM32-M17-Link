#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The fast link model against the radio's own modem on Rayleigh fading, which the model was not fitted to. -> results/model_check.csv"""
import csv, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alink  # noqa: E402,F401
from alink import HERE, linkmodel as L  # noqa: E402
from alink.traces import rayleigh_db  # noqa: E402

if __name__ == "__main__":
    chain = {(r["format"], float(r["doppler_hz"]), float(r["cn0_dbhz"])): float(r["right"]) for r in csv.DictReader(open(HERE / "results" / "phy_fading.csv"))}
    rows, seeds = [], 1200
    for name, m in L.MODES.items():
        for d in (1., 4., 10., 40.):
            for c in (46, 50, 54, 58, 62):
                if (m.key, d, float(c)) not in chain:
                    continue
                ok = []
                for s in range(seeds):
                    r = np.random.default_rng([s, 5])
                    b, e = L.frame_levels(c + rayleigh_db(75 * L.SUB, d, r), m.family)
                    ok.append(L.receive(name, e, 80, r.uniform(size=75), r.uniform(size=75), 0.)[0].mean())
                rows.append([name, d, c, chain[(m.key, d, float(c))], round(float(np.mean(ok)), 4)])
    with open(HERE / "results" / "model_check.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["mode", "doppler_hz", "cn0_dbhz", "modem_right", "model_right"])
        w.writerows(rows)
    for name in dict.fromkeys(r[0] for r in rows):
        for d in (1., 4., 10., 40.):
            print(name, d, [(r[2], r[3], r[4]) for r in rows if r[0] == name and r[1] == d])
    e = np.array([r[4] - r[3] for r in rows])
    print("mean error", e.mean().round(4), "rms", np.sqrt((e ** 2).mean()).round(4), "worst", rows[int(np.abs(e).argmax())])
