# SPDX-License-Identifier: MIT
"""Signal levels in one place. All dB values; noise density is ONE-SIDED (N0), complex baseband noise of bandwidth fs has total power N0*fs."""
from __future__ import annotations

import numpy as np
from scipy.special import erfc, ive
from scipy.stats import norm

REF_BW = 12500.0


def db(x):
    return 10 * np.log10(x)


def lin(x):
    return 10 ** (np.asarray(x, float) / 10)


def ebn0(cn0, info_bps):
    """C/N0 in dB-Hz and useful information rate -> Eb/N0 in dB."""
    return cn0 - db(info_bps)


def esn0(cn0, symbol_s):
    return cn0 + db(symbol_s)


def snr(cn0, bw=REF_BW):
    """Carrier power over the noise in bw."""
    return cn0 - db(bw)


def noise_sd(cn0, fs):
    """Standard deviation of EACH of I and Q for a unit-power carrier in complex samples at fs."""
    return float(np.sqrt(fs / lin(cn0) / 2))


def shannon_cn0(bps, bw=None):
    """Least C/N0 (dB-Hz) for a rate, in bandwidth bw or with unlimited bandwidth."""
    return db(bps * np.log(2)) if bw is None else db(bw * (2 ** (bps / bw) - 1))


def finite_block_energy(k, eps):
    """Least total E/N0 (dB) with which ANY scheme can send k bits once with error eps: unlimited bandwidth, no feedback, coherent or not
    (converse of Polyanskiy, Poor, Verdu 2011: 2^k <= 1 / Q(sqrt(2E) + Q^-1(1 - eps)))."""
    a, b, q = .1, 100. * k + 1000, norm.isf(1 - eps)
    for _ in range(200):
        m = (a + b) / 2
        a, b = (m, b) if -norm.logsf(np.sqrt(2 * m) + q) < k * np.log(2) else (a, m)
    return db(b)


def ber_bpsk(ebn0_db):
    return .5 * erfc(np.sqrt(lin(ebn0_db)))


def ser_mfsk_nc(esn0_db, M):
    """Symbol error rate, orthogonal M-FSK, non-coherent, exact (binomial sum in log domain is unstable for large M: integrate)."""
    s = 2 * float(lin(esn0_db))
    x = np.linspace(0, np.sqrt(s) + 14, 20001)
    p = x * np.exp(-(x - np.sqrt(s)) ** 2 / 2) * ive(0, x * np.sqrt(s))
    return float(1 - np.trapezoid(p * (-np.expm1(-x ** 2 / 2)) ** (M - 1), x))


def wilson(k, n, z=1.959964):
    """95 % interval of a proportion."""
    if n == 0:
        return 0., 1.
    p, d = k / n, 1 + z * z / n
    c, h = (p + z * z / 2 / n) / d, z * np.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / d
    return max(0., c - h), min(1., c + h)


def upper95(k, n):
    """One-sided 95 % upper bound of a proportion (Clopper-Pearson)."""
    from scipy.stats import beta
    return float(beta.ppf(.95, k + 1, n - k)) if n > k else 1.


def threshold(x, p, target):
    """Level where a rising success curve crosses target: isotonic fit, then a straight line in dB. nan if it is never reached."""
    x, p = np.asarray(x, float), np.asarray(p, float)
    o = np.argsort(x)
    x, p = x[o], np.maximum.accumulate(p[o]) / 2 + np.minimum.accumulate(p[o][::-1])[::-1] / 2
    if p[-1] < target or p[0] >= target:
        return float("nan")
    i = int(np.argmax(p >= target))
    return float(x[i - 1] + (target - p[i - 1]) / (p[i] - p[i - 1]) * (x[i] - x[i - 1]))
