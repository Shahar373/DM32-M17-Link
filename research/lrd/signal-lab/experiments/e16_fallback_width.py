#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""How wide should LRD-L be? Contract 1.0 says the radio has a +-1.7 kHz filter for weak signals and we do not know when it acts. One blind burst of 448
bits per trial, carrier offset within +-1 kHz or, trimmed, +-200 Hz. HARDWARE-CONSTRAINED SIMULATION. -> results/fallback_width.csv"""
import dataclasses
import time
import numpy as np
from common import run, save
from lrd import exchange as E, linear as N, modem as X, radio as R, units as U

BASE = E.linear_plan(448).mode
CASES = [(dev, half, off) for off in (200., 1000.) for half in (3750., 3000., 1700.) for dev in (600., 1000., 1400., 2000.)]
LEVELS = (28., 30., 32.)


def job(a):
    i, j, seed = a
    dev, half, off = CASES[i]
    m, r, rx = dataclasses.replace(BASE, dev=dev), np.random.default_rng([seed, i, j]), R.Dm32(half_hz=half)
    p, q = r.integers(0, 2, m.k - m.crc).astype(np.uint8), int(r.integers(1, 1 << 24))
    z = R.Channel(LEVELS[j], cfo=r.uniform(-off, off), ppm=r.uniform(-10, 10)).apply(N.send(m, X.seal(p, q), X.tag_of(q, 1)), r, .5, .3)
    ev = N.listen(R.dm32(z, rx, r.uniform()), [m], [q], rx=rx)
    return i, j, any(x["info"] is not None and (x["info"] == p).all() for x in ev)


if __name__ == "__main__":
    t, n, acc = time.time(), 32, {}
    for i, j, ok in run(job, [(i, j, s) for s in range(n) for i in range(len(CASES)) for j in range(len(LEVELS))], 4):
        acc[i, j] = acc.get((i, j), 0) + ok
    rows = [dict(deviation_hz=CASES[i][0], channel_filter_half_hz=CASES[i][1], carrier_offset_within_hz=CASES[i][2], cn0_dbhz=LEVELS[j], trials=n, decoded=k / n, lo95=U.wilson(k, n)[0], hi95=U.wilson(k, n)[1]) for (i, j), k in sorted(acc.items())]
    save("fallback_width", rows, t, seeds=f"0..{n - 1}")
    for i, c in enumerate(CASES):
        print(c, *(f"{acc[i, j] / n:.2f}" for j in range(len(LEVELS))))
