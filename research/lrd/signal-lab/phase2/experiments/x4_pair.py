#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Two made-up recordings of one LRD-M burst, DM32 and SDR, with their own noise, clock, oscillator, start, level, fading: is the alignment found, how exactly, and what does it
tell about the DM32's phase? SYNTHETIC. usage: x4_pair.py [level | faults | refuse] -> results/pair_<part>.csv"""
import sys
import time

import numpy as np

from base import run, save, show
from lrd import exchange as E
from lrdlab import iq as I, pair as Q, synth as S

TRUE = dict(ppm=11., hz=-3.7, late=1.3)
FAULTS = {"none": {}, "stops at 300 kHz": dict(limit_hz=3e5, up=128), "stops at 100 kHz": dict(limit_hz=1e5, up=64), "stops at 50 kHz": dict(limit_hz=5e4, up=64), "gain +6 %": dict(gain=1.06), "high-pass 0.1 Hz": dict(hp_hz=.1), "high-pass 1 Hz": dict(hp_hz=1.)}


def one(a):
    kind, cn0, more, fault, seed, opt = a
    n = f"pair-{seed}"
    S.SCENES[n] = ("", 32, dict(cn0=cn0, burst=True) if kind != "carrier" else dict(cn0=cn0, hz=300.), FAULTS[fault], {})
    x, _ = S.dm32(n)
    if kind == "inverted":
        x = -np.maximum(x, -32767)
    m = n
    if kind == "other signal":
        m = n + "x"
        S.SCENES[m] = S.SCENES[n]
    z = S.sdr(m, more=more, **{**TRUE, **opt})
    if kind == "fading":                                         # the SDR's antenna stands elsewhere: its own slow Rayleigh fading
        r = np.random.default_rng(seed)
        t, f = np.arange(z.size) / 48000, r.uniform(-.7, .7, 12)
        g = (np.exp(1j * r.uniform(0, 6.28, 12)) * np.exp(2j * np.pi * np.outer(t[::480], f))).sum(1) / np.sqrt(12)
        z = z * (np.interp(t, t[::480], g.real) + 1j * np.interp(t, t[::480], g.imag))
    q = I.Iq(z.astype(np.complex64), 48000., None, "", [], {}, {})
    r = Q.compare(x, I.channel(q, 9000.), S.COUNTS)
    k, p = r["match"], r.get("phase") or {}
    true = {**TRUE, **opt}
    e = lambda v: float(v) if v is not None else np.nan                       # noqa: E731
    return a[:4] + (str(opt),), (k["ok"], k["inverted"], abs(k["lag_s"] - true["late"]) * 1e3, k["ppm"] + true["ppm"], k["offset_hz"] + true["hz"] * (-1 if kind == "inverted" else 1), e(p.get("deficit_db")), e(p.get("scale")), e(p.get("cn0_dbhz")), k["peak"], k["why"])


if __name__ == "__main__":
    N = 6
    J = dict(level=[("signal", c, m, "none", {}) for c, m in ((50, 8), (40, 8), (36, 8), (30, 8), (26, 8), (24, 8), (22, 8), (20, 8), (24, 0), (24, 16))], faults=[("signal", 30, 10, f, {}) for f in FAULTS] + [("signal", 26, 10, f, {}) for f in ("stops at 300 kHz", "stops at 100 kHz")],
             refuse=[("inverted", 30, 10, "none", {}), ("fading", 30, 10, "none", {}), ("signal", 30, 10, "none", dict(ppm=60., hz=850.)), ("signal", 30, 10, "none", dict(ppm=-60., late=.7)), ("carrier", 30, 10, "none", {}), ("other signal", 30, 10, "none", {})])
    for part in sys.argv[1:] or list(J):
        t, acc, rows = time.time(), {}, []
        for k, v in run(one, [(a[0], a[1], a[2], a[3], s, a[4]) for a in J[part] for s in range(N)], 1):
            acc.setdefault(k, []).append(v)
        for (kind, c, m, f, o), v in acc.items():
            w = [q for q in v if q[0]]
            med = lambda i: float(np.median([q[i] for q in w])) if w else np.nan           # noqa: E731
            rms = lambda i: float(np.sqrt(np.mean([q[i] ** 2 for q in w]))) if w else np.nan  # noqa: E731
            d = np.array([q[5] for q in w])
            rows.append(dict(kind=kind, dm32_cn0_dbhz=c, sdr_better_by_db=m, fault=f, other=o, runs=len(v), matched=len(w), inverted=sum(q[1] for q in w), start_error_rms_ms=rms(2), clock_error_rms_ppm=rms(3), carrier_error_rms_hz=rms(4), phase_judged=int(np.isfinite(d).sum()),
                             deficit_db=float(np.nanmedian(d)) if np.isfinite(d).any() else np.nan, deficit_sd=float(np.nanstd(d)) if np.isfinite(d).any() else np.nan, scale=med(6), cn0_estimate=med(7), height=float(np.median([q[8] for q in v])), refusal=next((q[9] for q in v if not q[0]), "")))
        save(f"pair_{part}", rows, t, seeds=f"0..{N - 1}")
        show(rows)
