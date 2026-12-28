#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What a discriminator that saturates does to re-modulation. A click is a full turn of the phase in a very short time, so its peak frequency is far above
the channel. A digital discriminator that takes phase differences modulo one turn keeps the turn at any sample rate; one that stops at some frequency loses part
of it, and the phase wanders off. Idle tones, time and frequency given (IDEAL SIMULATION of the detector, DM32 sample path). -> results/click_limit.csv"""
import time
import numpy as np
from scipy import signal
from scipy.optimize import brentq
from common import run, save
from lrd import detect as D, radio as R, units as U

TONES = np.array([-100, -100 / 3, 100 / 3, 100.])
CASES = [(1, 0.), (8, 0.), (32, 0.), (2, 20e3), (8, 90e3), (8, 50e3), (32, 300e3), (32, 100e3), (32, 50e3), (32, 20e3)]
POINTS = [(30, 25.), (60, 22.), (30, 28.), (60, 25.)]


def job(a):
    i, j, seed = a
    (up, lim), (ms, c) = CASES[i], POINTS[j]
    r, T = np.random.default_rng([seed, j]), ms / 1000
    k = r.integers(0, 4, int(24. // T))
    z = signal.oaconvolve(R.Channel(c).apply(R.ideal_tx(TONES[k], T), r, .1, .1), R._if(3750., "fir"), "same")
    u = signal.resample_poly(z, up, 1) if up > 1 else z
    d = np.r_[0., np.angle(u[1:] * np.conj(u[:-1])) * up * R.FS / (2 * np.pi)]
    d = np.clip(d, -lim, lim) if lim else d
    d = signal.oaconvolve(signal.resample_poly(d, 1, up) if up > 1 else d, R._audio(), "same")
    x = np.clip(np.round(d[::3] * R.Dm32().counts), -32768, 32767)
    return i, j, int((D.energies(R.remod(x), .1, 0., TONES, T, k.size).argmax(1) != k).sum()), k.size


if __name__ == "__main__":
    t, acc = time.time(), {}
    for i, j, e, n in run(job, [(i, j, s) for s in range(8) for i in range(len(CASES)) for j in range(len(POINTS))], 4):
        a = acc.setdefault((i, j), [0, 0])
        a[0], a[1] = a[0] + e, a[1] + n
    rows = []
    for (i, j), (e, n) in sorted(acc.items()):
        (up, lim), (ms, c) = CASES[i], POINTS[j]
        ser = (e + .5) / (n + 1)
        eq = brentq(lambda x: U.ser_mfsk_nc(x, 4) - ser, -30, 25) if ser < .74 else float("nan")
        rows.append(dict(discriminator_khz=24 * up, saturates_at_khz=lim / 1e3 or "never", tone_ms=ms, cn0_dbhz=c, symbols=n, symbol_errors=ser, loss_against_iq_db=c + U.db(ms / 1000) - eq))
    save("click_limit", rows, t, seeds="0..7")
    for r in rows:
        print(*(f"{v:.3g}" if isinstance(v, float) else v for v in r.values()), sep=" | ")
