# SPDX-License-Identifier: MIT
"""Non-coherent tone detection, soft bits, and code-independent information measures."""
from __future__ import annotations

import functools

import numpy as np
from scipy.special import i0e, logsumexp

FS8 = 8000


@functools.cache
def gray(M):
    """tone index -> bits (rows), Gray labelled: neighbours differ in one bit."""
    m, g = int(np.log2(M)), np.arange(M) ^ (np.arange(M) >> 1)
    return ((g[:, None] >> np.arange(m - 1, -1, -1)) & 1).astype(np.uint8)


def map_tones(b, M):
    m = int(np.log2(M))
    v = np.asarray(b, int).reshape(-1, m) @ (1 << np.arange(m - 1, -1, -1))
    inv = np.empty(M, int)
    inv[np.arange(M) ^ (np.arange(M) >> 1)] = np.arange(M)
    return inv[v]


def energies(z, t0, f0, tones_hz, sym_s, nsym, fs=FS8, drift=0.):
    """|matched filter|^2 / samples of every symbol and tone. t0: start of the first symbol (s). Fractions of a sample are kept by interpolation
    of the running sum, so any symbol length works."""
    n = z.size
    t = np.arange(n) / fs
    e = np.empty((nsym, len(tones_hz)))
    at = (t0 + np.arange(nsym + 1) * sym_s) * fs
    at = np.clip(at, 0, n)
    a = at.astype(int)
    w = at - a
    for j, f in enumerate(tones_hz):
        c = np.concatenate([[0], np.cumsum(z * np.exp(-2j * np.pi * ((f0 + f) * t + drift * t * t / 2)))])
        s = c[a] + w * (c[np.minimum(a + 1, n)] - c[a])
        e[:, j] = np.abs(np.diff(s)) ** 2
    return e / (sym_s * fs)


def noise_and_signal(e):
    """Blind estimate from an energy table (symbols x tones): mean noise energy per tone N0 and mean signal energy Es, by moments and one
    refinement with the posterior of the sent tone."""
    M, tot = e.shape[1], e.sum(1).mean()
    n = max(np.sort(e, 1)[:, :-1].mean() * 1.15, 1e-30) if M > 2 else np.sort(e, 1)[:, 0].mean() * 2
    s = max(tot - M * n, .1 * n)
    for _ in range(8):
        p = _post(e, n, s)
        n = max(((1 - p) * e).sum() / ((1 - p).sum() + 1e-9), 1e-30)
        s = max((p * e).sum() / e.shape[0] - n, .05 * n)
    return n, s


def _lni0(x):
    return np.log(i0e(x)) + x


def _post(e, n, s):
    l = _lni0(2 * np.sqrt(e * s) / n)
    return np.exp(l - logsumexp(l, 1)[:, None])


def soft_bits(e, M, n=None, s=None, metric="i0"):
    """Energy table -> LLRs (positive = 0). metric: "i0" the exact non-coherent one for a steady signal, "linear" the exact one for Rayleigh
    fading that changes from symbol to symbol, "max" the largest-energy approximation of i0."""
    if n is None:
        n, s = noise_and_signal(e)
    x = e / n * (s / (s + n)) if metric == "linear" else _lni0(2 * np.sqrt(e * s) / n)
    B, out = gray(M).astype(bool), []
    for j in range(B.shape[1]):
        a, b = x[:, ~B[:, j]], x[:, B[:, j]]
        out.append(a.max(1) - b.max(1) if metric == "max" else logsumexp(a, 1) - logsumexp(b, 1))
    return np.stack(out, 1).ravel()


def gmi(L, b):
    """Information per coded bit a decoder can get from these LLRs (bits known to the simulation), best scale: 0..1."""
    x = np.asarray(L) * (1 - 2. * np.asarray(b))
    x = x / (np.abs(x).mean() + 1e-12)
    return max(1 - np.mean(np.logaddexp(0, -s * x)) / np.log(2) for s in np.geomspace(.05, 60, 40))


def bicm_info(M, esn0_db, rng, n=20000, coded_modulation=False, rayleigh=False):
    """Information per coded bit of ideal orthogonal M-FSK, non-coherent, by simulation of the energies."""
    es = 10 ** (esn0_db / 10)
    b = rng.integers(0, 2, n * int(np.log2(M)))
    k = map_tones(b, M)
    a = np.full(n, np.sqrt(es), complex)
    if rayleigh:
        a = a * (rng.normal(size=n) + 1j * rng.normal(size=n)) / np.sqrt(2)
    y = (rng.normal(size=(n, M)) + 1j * rng.normal(size=(n, M))) / np.sqrt(2)
    y[np.arange(n), k] += a
    e = np.abs(y) ** 2
    if coded_modulation:
        l = e * es / (1 + es) if rayleigh else _lni0(2 * np.sqrt(e * es))
        return 1 + np.mean(l[np.arange(n), k] - logsumexp(l, 1)) / np.log(M)
    L = soft_bits(e, M, 1., es, "linear" if rayleigh else "i0")
    return 1 - np.mean(np.logaddexp(0, -L * (1 - 2 * b))) / np.log(2)
