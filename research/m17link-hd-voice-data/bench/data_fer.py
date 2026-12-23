#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Frame loss of the HD DATA rates and of M17's packet frame, both through the DM32 receiver model (SIMULATION, ideal timing).
Output: results/data_fer.json"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from hdlab import fec, hdproto as H  # noqa: E402
from hdlab.wave import Wave, run  # noqa: E402
W, N, CN0 = Wave("chip", 4800, 4, 2400, "rrc", .2), 800, [42, 43, 44, 45, 46, 47, 48, 50, 52, 54]
# name -> (information bits before the tail, generators, copies)
F = {"header_x2": (240, fec.K7, 2), "mcs1": (178, fec.K7, 1), "mcs2": (240, fec.K7, 1), "mcs3": (304, fec.K7, 1), "m17_packet": (206, fec.K5, 1), "m17_lsf": (240, fec.K5, 1)}


def job(a):
    name, cn0, dop = a
    n, g, rep = F[name]
    t = 6 if g is fec.K7 else 4
    r = np.random.default_rng(int(cn0 * 7 + dop))
    k = N * (2 if dop else 1)
    u = np.concatenate([r.integers(0, 2, (k, n)), np.zeros((k, t), int)], 1).astype(np.uint8)
    m = fec.punct(2 * (n + t), 368)
    if name == "m17_packet":
        m = np.array(([1] * 7 + [0]) * 60, bool)[:420]                 # P3
    x = np.empty((k, 368), np.uint8)
    c = fec.conv(u, g)[:, m]
    x[:, H.IL] = c
    y = np.repeat(x ^ H.WH, rep, 0)
    L, _ = run(y.ravel(), W, cn0, r, "dm32", doppler=dop)
    L = (L.reshape(k, rep, 368) * (1 - 2.0 * H.WH)).sum(1)[:, H.IL]
    f = np.zeros((k, m.size), np.float32)
    f[:, m] = L
    return {"frame": name, "cn0": cn0, "doppler": dop, "fer": float((fec.viterbi(f, g) != u).any(1).mean())}


if __name__ == "__main__":
    jobs = [(n, c, 0) for n in F for c in CN0] + [(n, c, d) for n in F for d in (4, 40) for c in (46, 50, 54, 58, 62)]
    with Pool(3) as p:
        rows = p.map(job, jobs, chunksize=2)
    (HERE / "results" / "data_fer.json").write_text(json.dumps({"label": "SIMULATION", "receiver": "dm32", "rows": rows}))
    for n in F:
        for d in (0, 4, 40):
            print(f"{n:11}{d:3}", *(f"{r['cn0']}:{r['fer']:.3f}" for r in rows if r["frame"] == n and r["doppler"] == d))
