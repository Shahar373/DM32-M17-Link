# SPDX-License-Identifier: MIT
"""What the phase 3 experiments share: the candidate's formats, one received burst, results into phase3/results. Everything here is SIMULATION."""
import os
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
P3 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(P3 / "native"), str(P3.parent / "phase2"), str(P3.parent / "phase2" / "experiments"), str(P3.parent / "src")]
import numpy as np  # noqa: E402

import plans as PL  # noqa: E402  (phase 2)
import common  # noqa: E402  (phase 1)

common.RES = P3 / "results"
common.RES.mkdir(exist_ok=True)
from common import CPUS, run, save  # noqa: E402,F401
from base import show  # noqa: E402,F401
from plans import bracket, curve  # noqa: E402,F401
import build as B  # noqa: E402
from lrd import exchange as E, fec, modem as X, radio as R  # noqa: E402,F401
from lrdlab import path as H  # noqa: E402

DECODE_S, TURN_S, NOTICE_S = E.DECODE_S, E.TURN_S, E.NOTICE_S
OVER = 96 + 32 + 144                                    # tones that are not data: front, tags, answer


def nsym(seconds):
    """Data tones of a burst that ends, with its answer, 0.1 s before `seconds` are over (phase 2's rule: 1190 for 30 s)"""
    return int((seconds - .1 - DECODE_S - TURN_S - NOTICE_S) / .02 + 1e-9) // 2 * 2 - OVER


def point(levels, share, n, target=.9):
    """plans.curve() without its range, the same fit: for a caller that draws the runs again by itself. (The range of curve() is the 5th to the 95th percentile: a 90 % interval)"""
    from scipy.optimize import minimize
    x, k = np.asarray(levels, float), np.round(np.asarray(share) * n)
    if k.max() < target * n or k.min() > target * n:
        return float("nan")

    def cost(v):
        z = np.clip((x - v[0]) * np.exp(v[1]), -40, 40)
        return float(np.sum(n * np.logaddexp(0, z) - k * z)) + .02 * (v[1] - 1) ** 2
    v = min((minimize(cost, (c, 1.), method="Nelder-Mead") for c in (x.mean(), x.min(), x.max())), key=lambda r: r.fun).x
    return float(v[0] + np.log(target / (1 - target)) / np.exp(v[1]))


# rows of the table are phase 1's closing words for 96, 176, 288, 448, 576 bits. Three are used: they differ in 8, 7 and 5 of 8 tones
SHORT, MIDDLE, MAIN = (nsym(15.), 96), (nsym(20.), 176), (nsym(30.), 448)
FORMATS = [SHORT, MIDDLE, (0, 0), MAIN]


def mode(n, k, gens=fec.K9_3):
    """Phase 1's description of the same burst, for its Python receiver. The closing word there names k"""
    return X.Mode(f"{k}s1w50", k, n, reps=96, dev=300., front=96, word=8, gens=gens)


def wave(tones):
    return R.chip_tx(np.repeat(tones * 2. - 3, 96), 300.)


def spread(r, cfo=1000., drift=1., ppm=10.):
    return dict(cfo=float(r.uniform(-cfo, cfo)), drift=float(r.uniform(-drift, drift)), ppm=float(r.uniform(-ppm, ppm)))


def _angle(a, b, T, limit):
    """Phase that z gains on a straight line from a to b in time T, the frequency never beyond +-limit Hz. On a line it is w / ((t - t0)^2 + w^2): cut off exactly"""
    d = (b - a) / T
    q = np.abs(d) ** 2 + 1e-30
    t0, w = -(np.conj(d) * a).real / q, (np.conj(a) * d).imag / q
    w = np.where(np.abs(w) < 1e-15, 1e-15, w)
    g = np.arctan((T - t0) / w) + np.arctan(t0 / w)
    if limit:
        h = np.sqrt(np.maximum(0, np.abs(w) / (2 * np.pi * limit) - w * w))
        p, e = np.clip(t0 - h, 0, T), np.clip(t0 + h, 0, T)
        g += np.where(h > 0, np.sign(w) * 2 * np.pi * limit * (e - p) - np.arctan((e - t0) / w) + np.arctan((p - t0) / w), 0)
    return g


_X = np.arange(33) / 32
_CUBIC = np.c_[-_X * (_X - 1) * (_X - 2) / 6, (_X + 1) * (_X - 1) * (_X - 2) / 2, -(_X + 1) * _X * (_X - 2) / 2, (_X + 1) * _X * (_X - 1) / 6]


def stopped(z, limit, up=8):
    """A discriminator that stops at +-limit Hz, without a finite internal rate: the path of the band-limited signal between samples 5 us apart, finer (0.16 us) where it
    passes near zero, is taken as straight lines, and along a line the stop can be applied exactly"""
    u = H.signal.resample_poly(z, up, 1)
    T = 1 / (up * R.FS)
    g = np.r_[0, _angle(u[:-1], u[1:], T, limit)]
    near = np.flatnonzero(np.abs(u[1:-2]) + np.abs(u[2:-1]) < 6 * np.abs(u[2:-1] - u[1:-2])) + 1               # lines from u[i] to u[i + 1]
    for i in np.array_split(near, near.size // 20000 + 1):
        if i.size:
            v = np.stack([u[i - 1], u[i], u[i + 1], u[i + 2]], 1) @ _CUBIC.T
            g[i + 1] = _angle(v[:, :-1], v[:, 1:], T / 32, limit).sum(1)
    return H.signal.resample_poly(g / (2 * np.pi * T), 1, up)


def receive(z, hw=None, r=None):
    """Baseband with noise -> the radio's int16 samples. hw None: phase 1's radio; else a H.Hw with its faults (phase 2's model; a hard stop: stopped())"""
    if hw is None:
        return R.dm32(z, phase=float(r.uniform()) if r is not None else 0.)
    if hw.up or hw.modulo or hw.soft_hz or hw.lag_us:
        return H.receive(z, hw, r)
    find, H.frequency = H.frequency, lambda y, q: stopped(y, q.limit_hz)
    try:
        return H.receive(z, hw, r)
    finally:
        H.frequency = find
