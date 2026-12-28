#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""How well does the rebuilt phase replace IQ? Four receivers on the same noise, tone lengths 15 to 120 ms, time and frequency given.
  A linear   mean of the frequency samples over the tone            C limited   the limiter's input held to unit size (best a discriminator could do)
  B rebuilt  LRD-M's front                                          D iq        the complex signal itself
parts: receivers | converge (internal rate of the simulation, 24 kHz to 6 MHz) | impair (faults of the radio)
Loss: the Es/N0 at which an ideal receiver makes the same share of tone errors, against the one sent. REALISTIC SIMULATION. -> results/phase_<part>.csv"""
import dataclasses
import sys
import time

import numpy as np
from scipy import signal
from scipy.optimize import brentq

from base import merge, run, save, show
from lrd import detect as D, radio as R, units as U
from lrdlab import path as P, phase as H

T4 = np.array([-100, -100 / 3, 100 / 3, 100.])
ES, SEC = 9., 9.6                                                       # dB sent per tone, seconds a job
N = {15: 3, 30: 4, 60: 8, 120: 14}                                      # jobs a point
B = P.Hw()
LIMITS = (0., 300e3, 100e3, 50e3, 20e3)
CASES = {
    "receivers": [("", B)],
    "converge": [(f"stops at {'never' if not l else f'{l / 1e3:g} kHz'}, simulated at {24 * u} kHz", P.Hw(up=u, limit_hz=l)) for l in LIMITS for u in (1, 4, 16, 32, 64, 128, 256) if u * 12e3 > l and (u < 128 or l >= 100e3)],
    "impair": [("nothing", B), ("gain +1 %", P.Hw(counts=5.858)), ("gain +2 %", P.Hw(counts=5.916)), ("gain +5 %", P.Hw(counts=6.09)), ("gain -5 %", P.Hw(counts=5.51)),
               ("high-pass 0.03 Hz", P.Hw(hp_hz=.03)), ("high-pass 0.1 Hz", P.Hw(hp_hz=.1)), ("high-pass 0.3 Hz", P.Hw(hp_hz=.3)), ("high-pass 1 Hz", P.Hw(hp_hz=1.)),
               ("AFC 0.1 Hz", P.Hw(afc_hz=.1)), ("AFC 0.3 Hz", P.Hw(afc_hz=.3)), ("AFC 1 Hz", P.Hw(afc_hz=1.)),
               ("60 Hz rms after the detector", P.Hw(noise_hz=60)), ("samples clip at 2.8 kHz", P.Hw(clip=16384)), ("samples clip at 1.4 kHz", P.Hw(clip=8192)),
               ("detector 1 us slow", P.Hw(lag_us=1.)), ("detector 10 us slow", P.Hw(lag_us=10.)), ("bends at 100 kHz", P.Hw(soft_hz=100e3)), ("1 us slow, then stops at 100 kHz", P.Hw(lag_us=1., limit_hz=100e3)),
               ("phase differences modulo a turn at 48 kHz", P.Hw(modulo=2)), ("the same, 192 kHz", P.Hw(modulo=8)), ("filter 1.7 kHz", P.Hw(half_hz=1700.)), ("soft filter 3.75 kHz", P.Hw(shape="butter")), ("clock 20 ppm", P.Hw(drop_dc_ppm=20.))],
}


def job(a):
    part, i, ms, seed = a
    hw = CASES[part][i][1]
    r, T = np.random.default_rng([seed, ms]), ms / 1000
    k = r.integers(0, 4, int(SEC / T))
    lead = 1.2
    s = np.concatenate([np.ones(int(lead * R.FS)), R.ideal_tx(T4[k], T), np.ones(int(.1 * R.FS))])
    z = R.Channel(ES - U.db(T)).apply(s, r, 0, 0)
    f = signal.oaconvolve(z, R._if(hw.half_hz, "fir"), "same")
    x = P.receive(z, hw, r)
    iq, lim = z, f / np.abs(f)
    u = R.remod(x)
    e = [D.energies(u, lead, 0., T4, T, k.size), D.energies(lim, lead, 0., T4, T, k.size, R.FS), D.energies(iq, lead, 0., T4, T, k.size, R.FS)]
    bad = [int((v.argmax(1) != k).sum()) for v in e]
    c = np.r_[0, np.cumsum(R.linear(x))]
    at = np.round((lead + np.arange(k.size + 1) * T) * 8000).astype(int)
    m = np.diff(c[at]) / np.diff(at)
    bad.insert(0, int((np.abs(m[:, None] - np.median(m) - T4).argmin(1) != k).sum()))
    n8 = min(u.size, lim.size // 3)                                    # tone coherence: rebuilt against the limiter's own output
    q = H.blocks(u[int(lead * 8000):n8] * np.conj(lim[::3][int(lead * 8000):n8]), int(T * 8000))
    return (part, i, ms), (*bad, k.size, float(np.abs(q.mean(1)).sum()), len(q))


def loss(e, n):
    p = (e + .5) / (n + 1)
    return ES - brentq(lambda v: U.ser_mfsk_nc(v, 4) - p, -30, 25) if p < .73 else float("nan")


if __name__ == "__main__":
    for part in sys.argv[1:] or list(CASES):
        t, rows = time.time(), []
        jobs = [(part, i, ms, s) for i in range(len(CASES[part])) for ms, n in N.items() for s in range(n * (4 if part == "receivers" else 1)) if part != "converge" or ms in (30, 60)]
        for (_, i, ms), v in sorted(merge(run(job, jobs), None).items()):
            e, n = v[:4], v[4]
            base = dict(case=CASES[part][i][0], tone_ms=ms, cn0_dbhz=ES - U.db(ms / 1000), tones=n)
            if part == "receivers":
                rows.append(dict(base, **{f"loss_db_{w}": loss(x, n) for w, x in zip(("linear", "rebuilt", "limited", "iq"), e)}, tone_errors_linear=e[0] / n, tone_errors_iq=e[3] / n, coherence_with_limiter=v[5] / v[6]))
            else:
                a = loss(e[1], n)
                lo, hi = U.wilson(e[1], n)
                rows.append(dict(base, loss_against_iq_db=a - loss(e[3], n), tone_errors=e[1] / n, tone_errors_lo95=lo, tone_errors_hi95=hi, coherence_with_limiter=v[5] / v[6]))
        save(f"phase_{part}", rows, t, seeds=f"0..{max(N.values()) - 1}")
        show(rows)
