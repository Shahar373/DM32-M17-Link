# SPDX-License-Identifier: MIT
"""E2: what the receive path may do wrong, and how slow a symbol it still allows. SYNTHETIC.

  python tools/exp_impairments.py [quick]   writes results/impairments.json
Every row: C/N0 in dB-Hz for a raw bit error rate of 5 %, against the same signal with nothing wrong.
"""
import json, os, sys
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import exp_threshold as e

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = [dict(rate=r, m=4, dev=d, edge=1700, nsym=max(150, int(r * 8)), flat=True) for r, d in
        ((300, 450), (150, 300), (75, 300), (50, 300), (25, 300), (12.5, 300))]
SWEEPS = {
    "scale_err": [0, .003, .01, .02, .03, .05],
    "gain": [1, .5, .25],
    "hp": [0, .1, .3, 1, 3, 6],
    "undo": [1, 1.03, 1.1, 1.3],         # a 1 Hz high-pass, put back with its corner taken as this
    "adc": [0, 20, 60, 150],
    "skirt": [1.25, 1.5, 2.0],
    "edge": [1700, 2500, 3000, 3750],
}


def main():
    cn0s = np.arange(14, 51, 2.0)
    seeds = 1 if "quick" in sys.argv else 4
    cfg = [(k, v, dict(b, **{k: v}, **({"hp": 1} if k == "undo" else {}))) for k, vs in SWEEPS.items() for v in vs for b in BASE]
    with Pool() as pool:
        cur = e.curve(pool, [c for _, _, c in cfg], cn0s, seeds)
    rows = {}
    for (k, v, c), d in zip(cfg, cur):
        rows.setdefault(k, {}).setdefault(str(v), {})[str(c["rate"])] = {
            r: e.needed(cn0s, d[r], .05) for r in ("discriminator", "rebuilt_raw", "iq")}
    json.dump({"label": "SYNTHETIC", "signal": "4-FSK, D = 300 Hz (450 at 300/s), channel filter 1.7 kHz unless swept",
               "unit": "C/N0 in dB-Hz at 5 % raw bit errors", "rows": rows},
              open(os.path.join(HERE, "results", "impairments.json"), "w"), indent=1)
    print("rebuilt phase".ljust(20), *[f'{b["rate"]:>7}' for b in BASE])
    for k, vs in rows.items():
        for v, r in vs.items():
            print(f"{k} {v}".ljust(20), *[f'{str(x["rebuilt_raw"]):>7}' for x in r.values()], "   disc", *[f'{str(x["discriminator"]):>6}' for x in r.values()])


if __name__ == "__main__":
    main()
