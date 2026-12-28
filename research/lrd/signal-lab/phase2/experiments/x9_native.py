# SPDX-License-Identifier: MIT
"""The fixed-point receiver in C against the Python one on the same samples of the simulated radio, and its memory.
python experiments/x9_native.py sense | memory CSKY_BIN      -> native_sense.csv, native_memory.csv"""
import sys
import time
from multiprocessing import Pool

from base import CPUS as W, P2, save, show
import numpy as np

sys.path.insert(0, str(P2 / "native"))
import build as B  # noqa: E402
from lrd import exchange as E, modem as X, radio as R  # noqa: E402

RUNS = 80
PLANS = {v: E.radio_plans(v) for v in (30, 60)}
CASES = {("30", 448): (19.9, 20.6, 21.3), ("30", 96): (18.4, 19.1, 19.8), ("60", 448): (19.6, 20.3, 21.0), ("60", 96): (16.3, 17.0, 17.7), ("30-lean", 448): (19.9, 20.6, 21.3), ("60-narrow", 448): (19.6, 20.3, 21.0)}


def job(a):
    v, k, c, seed = a
    ms = int(v[:2])
    al = [p.mode for p in PLANS[ms].values()]
    m = PLANS[ms][k].mode
    r = np.random.default_rng([seed, ms, k])
    info = r.integers(0, 2, m.k - 24).astype(np.uint8)
    u, tag = X.seal(info, 1), X.tag_of(1, seed % 256)
    f = float(r.uniform(-500, 500) if "narrow" in v else r.uniform(-1000, 1000))
    y = R.Channel(c, cfo=f, drift=float(r.uniform(-1, 1)), ppm=float(r.uniform(-10, 10))).apply(X.send(X.tones_of(m, u, tag), m), r, 1., .5)
    x = R.dm32(y, phase=float(r.uniform()))
    done = [bool(e[1].k == k and (e[2] == u).all()) for e in B.Rx(v, al).feed(x) if e[0] == "done"]
    py = any(e["info"] is not None and (e["info"] == info).all() for e in X.listen(R.remod(x), al, [1], bits8=True)) if v in ("30", "60") else float("nan")
    return a[:3], any(done), py


if __name__ == "__main__":
    t = time.time()
    if sys.argv[1] == "memory":
        rows = B.sizes(sys.argv[2])
        save("native_memory", rows, t, seeds="none: compiler output, csky-elf-gcc -O2 -mcpu=ck803s")
    else:
        for v, _ in CASES:
            B.lib(v)
        acc = {}
        with Pool(W) as p:
            for k, c, y in p.imap_unordered(job, [(v, k, c, s) for s in range(RUNS) for (v, k), l in CASES.items() for c in l], 4):
                acc.setdefault(k, []).append((c, y))
        rows = [dict(variant=v, bits=k, cn0_dbhz=c, c_receiver=np.mean([q[0] for q in acc[v, k, c]]), python_receiver=np.mean([q[1] for q in acc[v, k, c]]), runs=RUNS) for (v, k), l in CASES.items() for c in l]
        save("native_sense", rows, t, seeds=f"0..{RUNS - 1}")
    show(rows)
