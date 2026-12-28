# SPDX-License-Identifier: MIT
"""HOST code (the firmware's own HD receiver, unmodified) on a SYNTHETIC signal: does an LRD burst just before an HD call cost the call, and does LRD alone open one?
Closes a gap: S2's test of the ordinary receiver uses M17 packets only. HD DATA uses the same modem and header, but its data path is not in this harness.

  LRD_S2=<checkout of research/lrd-signal-lab> M17LINK_FW_TREE=<prepared tree> python coexist_hd.py [runs]     -> ../results/phase3_coexist_hd.json"""
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
HERE = Path(__file__).resolve().parent
LAB = Path(os.environ.get("LRD_S2", ".")) / "research/lrd/signal-lab"
sys.path[:0] = [str(HERE.parent / "tools"), str(LAB / "src")]
import numpy as np

import prodmodem as P
P.TREE = os.environ.get("M17LINK_FW_TREE", P.TREE)
import exp_hd_false as F
from lrd import modem as X, radio as R


def job(a):
    kind, hd, lrd, seed = a
    r = np.random.default_rng([seed, int(hd), int(lrd), 3])
    t = np.r_[np.tile(X.word(96), 3), r.integers(0, 4, 226)]                                     # 5 s of it
    z = R.chip_tx(np.repeat(t * 2. - 3, 96), 300.) if kind != "noise" else np.zeros(5 * R.FS, complex)
    z = z * 10 ** ((lrd - hd) / 20)
    quiet = np.zeros(int(r.uniform(.025, .3) * R.FS), complex)
    call = R.chip_tx(np.tile(F.header(), 2), 2400.) if kind != "LRD alone" else np.zeros(9600, complex)
    z = np.r_[z * np.exp(2j * np.pi * r.uniform(-1000, 1000) * np.arange(z.size) / R.FS), quiet, call]
    return F.run(R.dm32(R.Channel(hd).apply(z, r, .3, .3), phase=float(r.uniform())))["hd_calls"]


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    rows = []
    with Pool() as p:
        for hd in (46, 50, 60):
            for kind, lrd in (("noise", 0), ("LRD", 25), ("LRD", hd), ("LRD", 70), ("LRD alone", hd)):
                v = p.map(job, [(kind, hd, lrd, s) for s in range(n)], 8)
                rows.append(dict(before=kind, hd_dbhz=hd, lrd_dbhz=lrd if kind != "noise" else None, runs=n, calls_heard=int(np.sum(np.array(v) > 0))))
                print(rows[-1], flush=True)
    (HERE.parent / "results/phase3_coexist_hd.json").write_text(json.dumps({"label": "HOST code, SYNTHETIC signal", "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
