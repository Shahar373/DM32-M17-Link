# SPDX-License-Identifier: MIT
"""The firmware's receive chain (native/hd_pipe.c) against noise: HD LIVE calls, and what the combined mode costs standard M17. SIMULATION -> results/hd_live_sweep.json"""
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "tests")]
import numpy as np  # noqa: E402
from air import HD, M17, air  # noqa: E402
from hdlab import native as N, pipe as P  # noqa: E402

CN0, CALLS, FRAMES = (52, 50, 48, 47, 46, 45, 44), 240, 40


def receive(z, hd, phase):
    r = P.Radio(hd)
    r.run(P.tap(z, phase=phase))
    r.close()
    k = [e[0] for e in r.events()]
    return k, r.rx() if hd else None


def one(a):
    cn0, s = a
    g = np.random.default_rng(s)
    z = air([(P.m17(7, 9, g.integers(0, 256, 16 * FRAMES, dtype=np.uint8).tobytes()), M17)], cn0=cn0, seed=s)
    x, y = receive(z, False, s / 40 % 1)[0].count("m17_voice"), receive(z, True, s / 40 % 1)[0].count("m17_voice")
    z = air([(N.burst(5, 6, g.integers(0, 256, 22 * FRAMES, dtype=np.uint8).tobytes()), HD)], cn0=cn0, seed=s)
    k, r = receive(z, True, s / 40 % 1)
    return cn0, x, y, r["frames"] - r["bad"], k[:1] == ["hd_start"], sum(q.startswith("m17") for q in receive(z, False, s / 40 % 1)[0])


if __name__ == "__main__":
    with Pool(4) as p:
        res = p.map(one, [(c, s) for c in CN0 for s in range(CALLS)], chunksize=8)
    out = []
    for c in CN0:
        q = np.array([r[1:] for r in res if r[0] == c], float)
        out.append({"cn0": c, "m17_alone": round(float(q[:, 0].mean()) / (FRAMES + 1), 4), "m17_beside_hd": round(float(q[:, 1].mean()) / (FRAMES + 1), 4),
                    "m17_calls_lost_whole": [int((q[:, i] < 4).sum()) for i in (0, 1)], "hd_good": round(float(q[:, 2].mean()) / FRAMES, 4),
                    "hd_named_by_header": round(float(q[:, 3].mean()), 3), "m17_events_from_hd_calls": int(q[:, 4].sum())})
        print(out[-1])
    (HERE / "results/hd_live_sweep.json").write_text(json.dumps({"label": "SIMULATION", "calls": CALLS, "frames": FRAMES, "points": out}, indent=1) + "\n")
