#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Today's link on the same task and the same 30 s: 100 Hebrew characters and a position, confirmed. FP3.1 HD DATA at its strongest rate, (1) as it is: three
tries, (2) stubborn: missing frames sent again until 30 s are over, which is the fair comparison of equal time, (3) both with the message compressed as
LRD does. And (4) a bound: today's waveform with every copy of 26 s added up perfectly, timing given (information of its soft bits; no such receiver exists).
Fast model src/lrd/fp31.py (it flatters FP3.1 in fast fading, see fp31_check.csv). -> results/yardstick.csv, results/yardstick_bound.csv"""
import time
import numpy as np
from common import run, save
from lrd import detect as D, fp31, radio as R, units as U

SIZES = {"100 Hebrew characters, UTF-8": 178, "100 Hebrew characters, compressed": 42, "position, FP3.1 body": 12, "position, 72 bits": 9}


def curve(a):
    what, tries, dop, c = a
    r, x = np.random.default_rng([len(what), tries, int(dop), int(c * 10)]), []
    for _ in range(600):
        if dop:
            g = R.fading(6400, 200., dop, r)
            v = c + U.db(np.abs(g) ** 2 + 1e-9)
        else:
            v = np.full(6400, c)
        x.append(fp31.exchange(v, v, SIZES[what], r, tries=tries))
    g, ok, air, _ = np.array(x).T
    y = np.isfinite(ok)
    return dict(message=what, bytes=SIZES[what], tries="3" if tries == 3 else "until 30 s", rayleigh_doppler_hz=dop, cn0_dbhz=c, runs=len(x), confirmed=y.mean(), delivered=np.isfinite(g).mean(), latency_median_s=float(np.median(ok[y])) if y.any() else np.nan,
                latency_p95_s=float(np.quantile(ok[y], .95)) if y.any() else np.nan, sender_airtime_mean_s=air.mean())


def weak(a):
    """Information per coded bit of today's 4FSK far below its threshold: mean and spread of the right-signed soft values."""
    c, seed = a
    n, r = 24000, np.random.default_rng([seed, int(c * 10)])
    b = r.integers(0, 2, 2 * n)
    lv = np.array([-3., -1., 1., 3.])[D.map_tones(b, 4)]
    y = R.linear(R.dm32(R.Channel(c).apply(R.chip_tx(lv, 2400.), r, .05, .05)))
    k = np.concatenate([[0], np.cumsum(np.clip(y, -4000, 4000))])
    at = (.05 + np.arange(n + 1) / 4800) * 8000 + .5
    s = np.diff(np.interp(at, np.arange(k.size), k))
    s -= s.mean()
    w = 1 - 2. * b.reshape(-1, 2)
    m = np.abs(s) - np.abs(s).mean()
    return c, *[(q.mean(), (q ** 2).mean()) for q in (-s * w[:, 0], m * w[:, 1])]


if __name__ == "__main__":
    t = time.time()
    J = [(w, k, d, float(c)) for w in SIZES for k in (3, 99) for d in (0., 1., 10.) for c in np.arange(40, 49, .5 if not d else 1.) if True] + [(w, k, d, float(c)) for w in SIZES for k in (3, 99) for d in (1., 10.) for c in range(49, 66)]
    rows = run(curve, J, 4)
    save("yardstick", rows, t)
    for w in SIZES:
        for k in ("3", "until 30 s"):
            for d in (0., 1., 10.):
                v = [r for r in rows if (r["message"], r["tries"], r["rayleigh_doppler_hz"]) == (w, k, d)]
                print(f"{w:36} {k:11} fd {d:3.0f}", *[f"{int(100 * p)}%: {U.threshold([r['cn0_dbhz'] for r in v], [r['confirmed'] for r in v], p):.1f}" for p in (.5, .9, .95, .99)], flush=True)
    t, acc = time.time(), {}
    for c, *v in run(weak, [(float(c), s) for c in range(26, 44, 1) for s in range(24)], 4):
        acc.setdefault(c, []).append(v)
    rows = []
    for c, v in acc.items():
        q = np.mean(v, 0)                                               # (bit, moment)
        rows.append(dict(cn0_dbhz=c, information_per_coded_bit=float(np.mean(q[:, 0] ** 2 / (q[:, 1] - q[:, 0] ** 2)) / 2 / np.log(2)), symbols=24 * 24000))
    for r in rows:
        r["bits_in_26_s"] = r["information_per_coded_bit"] * 9600 * 26
        print(r["cn0_dbhz"], f"{r['information_per_coded_bit']:.5f} {r['bits_in_26_s']:.0f}")
    save("yardstick_bound", rows, t, seeds="0..23")
