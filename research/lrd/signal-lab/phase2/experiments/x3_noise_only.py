#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Can noise alone show whether clicks arrive as whole turns? A discriminator that stops at some frequency changes the statistics of its noise; so do an unknown filter,
gain and audio response. Receivers are drawn at random over what the contract leaves open, half of them with a stop. A linear classifier is trained on
half of them and judged on the rest. REALISTIC SIMULATION. -> results/noise_only.csv, results/noise_only_power.csv"""
import time

import numpy as np
from scipy import signal

from base import run, save, show
from lrd import radio as R
from lrdlab import path as P

LIMITS = (0., 300e3, 100e3, 50e3, 20e3)
UP = (32, 64, 64, 32, 32)                                    # internal rate 24 kHz x this: the band must reach beyond the stop
SEC, EACH = 20., 60
NAMES = ("rms", "kurtosis", "0-100 Hz / 1 kHz", "100-500 Hz / 1 kHz", "2 kHz / 1 kHz", "2.8 kHz / 1 kHz", "peak per ms (99.9 %)", "share at the rail")


def features(x):
    v = x.astype(float)
    f, p = signal.welch(v, 8000, nperseg=4096)
    b = lambda lo, hi: 10 * np.log10(p[(f >= lo) & (f < hi)].mean())                            # noqa: E731
    k = b(900, 1100)
    m = np.abs(v[:v.size // 8 * 8].reshape(-1, 8)).max(1)
    return [20 * np.log10(v.std()), float(((v - v.mean()) ** 4).mean() / v.var() ** 2), b(4, 100) - k, b(100, 500) - k, b(1900, 2100) - k, b(2700, 2900) - k, 20 * np.log10(np.quantile(m, .999)), float((np.abs(v) >= 32767).mean() * 1e3)]


def job(a):
    j, i, known = a
    r = np.random.default_rng([j, 77])
    u = r.uniform
    hw = P.Hw(limit_hz=LIMITS[i], up=UP[i]) if known else P.Hw(limit_hz=LIMITS[i], up=UP[i], half_hz=float(u(3500, 4000)), shape=str(r.choice(["fir", "butter"])), counts=float(u(5.0, 5.8)))
    x = P.receive(P.noise(SEC, np.random.default_rng([j, i, 5])), hw).astype(float)
    if not known:                                                       # tilt of the unknown analog wire: up to 1 dB each way at 3 kHz
        g = 10 ** (u(-1, 1) / 20)
        x = signal.convolve(x, signal.firwin2(65, [0, 1000, 3000, 4000], [1, 1, g, g], fs=8000), "same")
    return i, known, features(np.clip(np.round(x), -32768, 32767))


def auc(a, b):
    return float((np.asarray(a)[:, None] < np.asarray(b)[None]).mean() + .5 * (np.asarray(a)[:, None] == np.asarray(b)[None]).mean())


if __name__ == "__main__":
    t, d = time.time(), {}
    for i, k, v in run(job, [(j, i, k) for j in range(EACH) for i in range(len(LIMITS)) for k in (True, False)], 4):
        d.setdefault((i, k), []).append(v)
    rows, power = [], []
    for (i, k), v in sorted(d.items()):
        m, s = np.mean(v, 0), np.std(v, 0)
        rows.append(dict(stops_at_khz=LIMITS[i] / 1e3 or "never", everything_else="known exactly" if k else "unknown as today", receivers=len(v), **{n: f"{a:.3f} +- {b:.3f}" for n, a, b in zip(NAMES, m, s)}))
        if i:
            A, B, h = np.array(d[0, k]), np.array(v), EACH // 2
            mu, sd = A[:h].mean(0), A[:h].std(0) + 1e-9
            a, b = (A - mu) / sd, (B - mu) / sd
            c = np.cov(np.r_[a[:h] - a[:h].mean(0), b[:h] - b[:h].mean(0)].T) + .05 * np.eye(len(NAMES))
            w = np.linalg.solve(c, b[:h].mean(0) - a[:h].mean(0))
            power.append(dict(stops_at_khz=LIMITS[i] / 1e3, everything_else="known exactly" if k else "unknown as today", chance_to_order_a_pair_right=auc(a[h:] @ w, b[h:] @ w), judged_on=f"{h}+{h} receivers"))
    save("noise_only", rows, t, seeds=f"0..{EACH - 1}")
    save("noise_only_power", power, t, seeds=f"0..{EACH - 1}")
    show(rows)
    show(power)
