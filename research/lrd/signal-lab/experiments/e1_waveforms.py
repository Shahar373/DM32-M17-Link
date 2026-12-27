#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase B screening, without a code: least C/N0 at which the soft bits still carry 0.5 bit per coded bit (what an ideal rate 1/2 code needs), for
2- and 4-FSK from 4800 to 12.5 symbols/s, deviation swept, on three receivers. Steady signal, time and frequency given. -> results/waveforms.csv
  iq      complex samples, tone energies          remod   DM32 samples re-modulated, tone energies
  linear  DM32 samples, mean frequency of a symbol (what a slower FP3.1 modem would do)"""
import time
import numpy as np
from common import run, save
from lrd import detect as D, radio as R, units as U

RATES = {4800: 1, 2400: 2, 1200: 4, 600: 8, 300: 16, 150: 32, 75: 64, 50: 96, 25: 192, 12.5: 384}


def info(rate, M, dev, model, cn0, seed):
    n = RATES[rate]
    nsym = int(min(6000, max(700, 45 * rate)))
    r = np.random.default_rng([seed, n, M, int(dev), int(cn0 * 10), len(model)])
    b = r.integers(0, 2, nsym * (M // 2))
    k = D.map_tones(b, M)
    lv = (np.array([-3., 3.]) if M == 2 else np.array([-3., -1., 1., 3.]))[k]
    z = R.Channel(cn0).apply(R.chip_tx(np.repeat(lv, n), dev), r, .05, .05)
    y = R.front(z, model, None)
    if model == "linear":
        c = np.concatenate([[0], np.cumsum(y)])
        at = (.05 + np.arange(nsym + 1) / rate) * 8000 + .5
        s = np.diff(np.interp(at, np.arange(c.size), c)) / np.diff(at)
        A = np.stack([lv, np.ones(nsym)], 1)
        g, o = np.linalg.lstsq(A, s, rcond=None)[0]
        s = (s - o) / g
        L = -s if M == 2 else np.stack([-np.clip(s, -9, 9) * 2, np.abs(s) - 2], 1).ravel()     # Gray: 00 01 11 10 from -3 to +3
        if M == 4:                                                                       # exact metric for the measured spread
            v = np.var(s - lv)
            q = -(s[:, None] - np.array([-3., -1., 1., 3.])) ** 2 / 2 / v
            B = D.gray(4).astype(bool)
            L = np.stack([np.logaddexp.reduce(q[:, ~B[:, j]], 1) - np.logaddexp.reduce(q[:, B[:, j]], 1) for j in (0, 1)], 1).ravel()
    else:
        e = D.energies(y, .05 + 6e-5, 0., np.array([-1, 1.]) * dev if M == 2 else np.array([-1, -1 / 3, 1 / 3, 1]) * dev, 1 / rate, nsym)
        L = D.soft_bits(e, M)
    return D.gmi(L, b)


def job(a):
    rate, M, dev, model = a
    hi, lo = 56., 6.
    for _ in range(9):                                              # bisection: the curve rises
        c = (hi + lo) / 2
        hi, lo = (c, lo) if info(rate, M, dev, model, c, 1) >= .5 else (hi, c)
    c = (hi + lo) / 2
    bps = rate * (M // 2) / 2
    return dict(receiver=model, levels=M, symbol_rate=rate, dev_hz=round(dev, 1), info_bps_at_half=bps, cn0_dbhz=round(c, 2), ebn0_db=round(U.ebn0(c, bps), 2), snr_12k5_db=round(U.snr(c), 2),
                obw99_hz=round(R.occupied(R.chip_tx(np.repeat(np.random.default_rng(1).choice([-3., 3.] if M == 2 else [-3., -1., 1., 3.], max(400, 24000 // RATES[rate])), RATES[rate]), dev))))


if __name__ == "__main__":
    t, J = time.time(), []
    for rate in RATES:
        for M in (2, 4):
            step = rate if M == 2 else rate * 1.
            o = step / 2 if M == 2 else step * 1.5                  # orthogonal spacing = symbol rate
            dev = sorted({max(o, 100.), *(d for d in (2400.,) if o < 2400)}) if o <= 3000 else [2400.]
            for m in ("iq", "remod"):
                J += [(rate, M, d, m) for d in dev[:1]]
            J += [(rate, M, d, "linear") for d in (300., 600., 1200., 1800., 2400., 3000.) if d >= rate / 4]
    rows = run(job, J)
    save("waveforms", rows, t, seed=1)
    for r in rows:
        print(*r.values())
