#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""One burst, received blind (time, carrier, format, level unknown): which tone length, front and number of tones fit the 30 s budget best?
HARDWARE-CONSTRAINED SIMULATION for "remod", IDEAL SIMULATION for "iq". usage: e6_bursts.py [text|gps|doppler ...] -> results/bursts_<part>.csv"""
import sys
import time
import numpy as np
from common import run, save
from lrd import modem as X, radio as R, units as U

# all leave time for turnaround, answer and margin inside 30 s (docs/PROTOCOL.md)
T30 = X.Mode("text30", 448, 800)
SETS = {
    "text": ([T30, X.Mode("text30f48", 448, 784, front=48), X.Mode("text60", 448, 384, reps=288), X.Mode("text15", 448, 1600, reps=72, front=64, tags=4),
              X.Mode("text30m16", 448, 800, dev=250., M=16)], (18., 19., 20., 21., 22.)),
    "gps": ([X.Mode("gps30", 96, 670, front=96, tags=4), X.Mode("gps60", 96, 336, reps=288, front=48), X.Mode("gps60f64", 96, 320, reps=288, front=64),
             X.Mode("gps120", 96, 160, reps=576, front=32), X.Mode("gps60m16", 96, 336, reps=288, front=48, dev=125., M=16)], (13., 14., 15., 16., 17., 18.)),
}


def trial(a):
    m, model, cn0, dop, seed = a
    r = np.random.default_rng([seed, int(cn0 * 10), int(dop * 10), m.reps, m.front, m.M, m.k])
    p = r.integers(0, 2, m.k - m.crc).astype(np.uint8)
    pair, msg = int(r.integers(1, 1 << 16)), int(r.integers(0, 256))
    cfo = r.uniform(-1000, 1000)
    z = R.Channel(cn0, cfo=cfo, ppm=r.uniform(-10, 10), drift=r.uniform(-1, 1), doppler=dop).apply(X.send(X.tones_of(m, X.seal(p, pair), X.tag_of(pair, msg)), m), r, r.uniform(.3, 1.), .3)
    e = X.listen(R.front(z, model, r), [m], [pair, pair + 1])
    found = any(abs(x["f0"] - cfo) < 25 and x["tag"] == X.tag_of(pair, msg) for x in e)
    return m.name, model, cn0, dop, found, any(x["info"] is not None and (x["info"] == p).all() for x in e), any(x["info"] is not None and (x["info"] != p).any() for x in e)


if __name__ == "__main__":
    for part in sys.argv[1:] or ("text", "gps", "doppler"):
        t = time.time()
        if part == "doppler":
            ms = [SETS["text"][0][i] for i in (0, 2, 3)] + [SETS["gps"][0][i] for i in (0, 1)]
            J = [(m, "remod", c + (0 if m.k > 100 else -4), d, s) for m in ms for d, cs in ((1., (22., 26., 30.)), (10., (22., 26.)), (40., (22., 26., 30.))) for c in cs for s in range(32)]
        else:
            ms, cs = SETS[part]
            J = [(m, f, c, 0., s) for m in ms for f in ("remod", "iq") for c in (cs if f == "remod" else cs[:-1]) for s in range(48)]
        acc = {}
        for *k, a, b, w in run(trial, J, 4):
            acc.setdefault(tuple(k), []).append((a, b, w))
        M = {m.name: m for m in ms}
        rows = []
        for (n, f, c, d), v in acc.items():
            g, b, w = np.sum(v, 0)
            lo, hi = U.wilson(b, len(v))
            rows.append(dict(mode=n, receiver=f, cn0_dbhz=c, rayleigh_doppler_hz=d, tone_ms=1000 * M[n].sym_s, tones=M[n].M, burst_s=M[n].airtime, trials=len(v), found=g / len(v), decoded=b / len(v), lo95=lo, hi95=hi, wrong=int(w)))
        save(f"bursts_{part}", rows, t, seeds="0..%d" % (len(v) - 1))
        for n in M:
            for f in ("remod", "iq"):
                for d in sorted({r["rayleigh_doppler_hz"] for r in rows}):
                    q = [r for r in rows if (r["mode"], r["receiver"], r["rayleigh_doppler_hz"]) == (n, f, d)]
                    if q:
                        print(f"{n:10} {f:5} {d:4.0f} Hz " + "  ".join(f"{r['cn0_dbhz']:.0f}: {r['found']:.2f}/{r['decoded']:.2f}" for r in q), flush=True)
