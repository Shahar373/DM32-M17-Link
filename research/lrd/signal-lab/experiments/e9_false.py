#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What does the receiver do when nobody calls it? Five text formats, 60 ms and 30 ms tones, 16 known peers, on noise, today's 4FSK, FM voice-like
modulation, a drifting carrier and other people's LRD bursts. Openings cost only computing; an accepted message would be an error.
-> results/false.csv"""
import time
import numpy as np
from scipy import signal
from common import run, save
from lrd import linear as N, modem as X, packet as P, radio as R

SEC = 60
FORMATS = [X.Mode(f"{k}t{int(1000 * reps / 4800)}", k, 400 if reps == 144 else 200, reps=reps, front=48) for reps in (144, 288) for k in P.CLASSES]
LIN = N.Mode("448L", 448, 18)


def other(kind, r):
    n = SEC * R.FS
    if kind == "FP3.1 4FSK":
        return R.chip_tx(r.choice([-3., -1., 1., 3.], SEC * R.SYM), 2400.)[:n]
    if kind == "FM voice-like":
        b, a = signal.butter(2, [300, 3000], "band", fs=R.FS)
        s = signal.lfilter(b, a, r.normal(size=n)) * (np.repeat(r.uniform(size=SEC * 5), R.FS // 5) ** 2)
        return np.exp(2j * np.pi * np.cumsum(np.clip(s / s.std() * 900, -2500, 2500)) / R.FS)
    if kind == "drifting carrier":
        t = np.arange(n) / R.FS
        return np.exp(2j * np.pi * (r.uniform(-900, 900) * t + r.uniform(-2, 2) * t * t / 2))
    if kind == "other people's LRD":
        z = []
        while sum(map(len, z)) < n:
            m = FORMATS[r.integers(len(FORMATS))]
            q = int(r.integers(1000, 1 << 24))
            z += [X.send(X.tones_of(m, X.seal(r.integers(0, 2, m.k - 24).astype(np.uint8), q), X.tag_of(q, int(r.integers(256)))), m), X.send(X.answer_tones(q, int(r.integers(256)), 1, 96), m)]
        return np.concatenate(z)[:n]
    return np.zeros(n, complex)


def job(a):
    kind, cn0, model, seed = a
    r = np.random.default_rng([seed, len(kind), len(model)])
    z = R.Channel(cn0, cfo=r.uniform(-500, 500)).apply(other(kind, r), r, 0, 0)
    if model == "linear":
        x = R.dm32(z)
        ev = N.listen(x, [LIN], list(range(1, 17)), tries=5)
        m = LIN
        h = N.hear_answer(x, m, N.answer((3, 4, 1), 3072, m), (0., .16))[0]
    else:
        y = R.front(z, model, r)
        ev = [e for g in (FORMATS[:5], FORMATS[5:]) for e in X.listen(y, g, list(range(1, 17)), tries=5)]
        h = X.hear_answer(y, FORMATS[5], X.answer_tones(3, 4, 1, 64), (0., .16))[0]
    return kind, model, len(ev), sum(e["info"] is not None for e in ev), max([e["score"] for e in ev], default=0.), h


if __name__ == "__main__":
    t = time.time()
    J = [(k, c, m, s) for k, c, n in (("noise", 30., 60), ("FP3.1 4FSK", 60., 24), ("FM voice-like", 60., 24), ("drifting carrier", 40., 24), ("other people's LRD", 30., 24)) for m in ("remod", "iq", "linear") for s in range(n)]
    acc = {}
    for k, m, *v in run(job, J, 2):
        acc.setdefault((k, m), []).append(v)
    rows = []
    for (k, m), v in acc.items():
        v = np.array(v, float)
        h = len(v) * SEC / 3600
        rows.append(dict(on_the_air=k, receiver=m, formats=1 if m == "linear" else len(FORMATS), hours=h, openings_per_hour=v[:, 0].sum() / h, accepted=int(v[:, 1].sum()), accepted_per_hour_upper95=3 / h,
                         highest_score=v[:, 2].max(), false_answers=int(v[:, 3].sum()), answer_tests=len(v)))
        print(*rows[-1].values(), flush=True)
    save("false", rows, t)
