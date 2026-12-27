# SPDX-License-Identifier: MIT
"""E6: noise, a bare carrier, then a slow message: does the receiver end on the true sync? SYNTHETIC.

  python tools/exp_onset.py          writes results/onset.json
A carrier that starts looks like part of the pattern. Two rules: keep to the first hit, or let one 1.25 times better replace it.
"""
import json, os, sys
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import path_model as pm, detector as D
from exp_link import send, PAT

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RATE, SPT, LIMIT, SHARE, TRIES = 50, 160, 133, 128, 40


def one(a):
    cn0, lead, seed = a
    rng = np.random.default_rng([seed, int(lead * 1000), cn0])
    n0, n1 = int(rng.integers(24000, 30000)), int(lead * pm.FS)
    f = np.concatenate([np.zeros(n1), send(np.r_[PAT, rng.integers(0, 4, 60)], RATE)]) + rng.uniform(-900, 900)
    x = np.concatenate([np.zeros(n0), np.exp(2j * np.pi * np.cumsum(f) / pm.FS), np.zeros(8000)])
    b = D.run(pm.firmware_samples(pm.discriminator(pm.if_filter(pm.add_noise(x, cn0, rng), 1700)), .5), RATE, 300)
    true = (n0 + n1) / 6 + 16 * SPT
    ok = np.nonzero((b[:, 0] > LIMIT) & (b[:, 3] >= SHARE) & (b[:, 2] > 17 * SPT))[0]
    if not len(ok):
        return False, False
    near = ok[ok <= ok[0] + 10]
    top = at = 0
    for i in ok:
        if b[i, 0] > 1.25 * top:
            top, at = b[i, 0], b[i, 2]
    return bool(abs(b[near[np.argmax(b[near, 0])], 2] - true) < SPT / 2), bool(abs(at - true) < SPT / 2)


if __name__ == "__main__":
    rows = []
    with Pool() as pool:
        for lead in (.045, .3, 1.0):
            for c in (28, 35, 50):
                r = np.sum(pool.map(one, [(c, lead, s) for s in range(TRIES)]), 0)
                rows.append(dict(bare_carrier_s=lead, cn0=c, tries=TRIES, right_keeping_the_first=int(r[0]), right_with_replacement=int(r[1])))
                print(rows[-1])
    json.dump({"label": "SYNTHETIC", "rate": RATE, "rows": rows}, open(os.path.join(HERE, "results", "onset.json"), "w"), indent=1)
