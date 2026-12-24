#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""AR-4: how often a receiver that hears no header takes a transmission for another mode, by rule. SIMULATION, the radio's own modem and framer.
Every transmission is joined at a random frame; the same units are offered to every rule. -> results/recognition.csv
usage: recognition.py [transmissions in thousands per sent kind]"""
import csv, sys, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alink import HERE, phy as P  # noqa: E402
from alink.recog import first  # noqa: E402

TRY = ("hd", "mbe24r3", "c16x2")
RULES = {"1 frame": (1, False), "2 agree": (2, False), "2 agree + place": (2, True), "3 agree + place": (3, True), "4 agree + place": (4, True)}
N, SENT = 24, (*TRY, "std", "random", "noise")


def job(a):
    kind, seed = a
    r = np.random.default_rng([seed, SENT.index(kind), 77])
    c = float(r.uniform(43, 50))
    if kind == "noise":
        x = P.signal(np.zeros(0), -20, r, lead=.0, tail=1.)
    elif kind == "random":
        x = P.signal(r.choice([-3., -1., 1., 3.], 4800), c, r, lead=0.)
    else:
        s, _, _ = P.call(kind, N + 2, r, header=False)
        x = P.signal(s[192 + int(r.integers(0, 384)):-192], c, r, lead=0.)
    rec, _ = P.run(x, TRY, 25, 12)
    me = TRY.index(kind) if kind in TRY else -1
    out = []
    for need, count in RULES.values():
        d = first(rec, need, count)
        out.append([d is not None, d is not None and d[0] != me, d is not None and d[0] == me and d[1] <= 1.])
    return kind, np.array(out, float), x.size / 8000


if __name__ == "__main__":
    n = int(float(sys.argv[1] if len(sys.argv) > 1 else 4) * 1000)
    acc, sec, t = {}, {}, time.time()
    with Pool(4) as p:
        for k, v, s in p.imap_unordered(job, [(k, i) for i in range(n) for k in SENT], chunksize=64):
            acc[k] = acc.get(k, 0) + v
            sec[k] = sec.get(k, 0) + s
    with open(HERE / "results" / "recognition.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["sent", "rule", "transmissions", "seconds", "decided", "decided_wrong", "wrong_share", "wrong_share_upper95", "right_within_1s"])
        for k in (*SENT, "all voice modes"):
            v, m, q = (acc[k], n, sec[k]) if k in acc else (sum(acc[x] for x in TRY), 3 * n, sum(sec[x] for x in TRY))
            for name, a in zip(RULES, v):
                bad = int(a[1])
                from scipy.stats import beta
                w.writerow([k, name, m, round(q), int(a[0]), bad, f"{bad / m:.2e}", f"{beta.ppf(.95, bad + 1, m - bad):.2e}", round(a[2] / m, 4) if k not in ("std", "random", "noise") else ""])
    print(round(time.time() - t), "s")
