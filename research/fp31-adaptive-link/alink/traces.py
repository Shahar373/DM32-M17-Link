# SPDX-License-Identifier: MIT
"""The scenarios: C/N0 in both directions every 5 ms, and what else goes wrong. One seed gives one conversation; every algorithm meets the same."""
from __future__ import annotations

import dataclasses

import numpy as np

STEP_S = .005
MINUTES = 10


def rayleigh_db(n, doppler, rng, paths=16, step=STEP_S):
    t = np.arange(n, dtype=np.float32) * np.float32(step)
    a = 2 * np.pi * (np.arange(paths) + rng.uniform()) / paths
    z = np.zeros(n, np.complex64)
    for x, p in zip(np.cos(a), rng.uniform(0, 2 * np.pi, paths)):
        z += np.exp(1j * (np.float32(2 * np.pi * doppler * x) * t + np.float32(p)))
    return 10 * np.log10(np.maximum(np.abs(z) ** 2 / paths, 1e-6))


def shadow_db(n, sigma, corr_s, rng):
    """Slow log-normal shadowing: one value a second, joined by straight lines."""
    m = int(n * STEP_S) + 2
    r, x = np.exp(-1 / corr_s), np.empty(m)
    x[0] = rng.normal()
    for i, e in enumerate(rng.normal(size=m - 1) * np.sqrt(1 - r * r)):
        x[i + 1] = r * x[i] + e
    return sigma * np.interp(np.arange(n) * STEP_S, np.arange(m), x)


@dataclasses.dataclass
class Trace:
    ab: np.ndarray                              # C/N0 at B of what A sends, dB-Hz per 5 ms
    ba: np.ndarray
    fb_loss: float = 0.                         # share of reports that vanish on top of the channel
    fb_corrupt: float = 0.                      # share that arrive damaged
    fb_delay: int = 0                           # turns a report is held back
    reboot: tuple = ()                          # (second, station)
    offset_hz: float = 0.
    ppm: float = 0.
    fp3_peer: bool = False                      # station B is FP3 with HD, sends no reports, cannot decode long range
    steps: tuple = ()                           # (second, "up" or "down", modes that are right after it)
    silence: tuple = ()                         # (from, to) seconds in which nobody talks


def cap(x, level):
    """Interference as a ceiling on C/(N0+I)."""
    return -10 * np.log10(10 ** (-x / 10) + 10 ** (-np.asarray(level) / 10))


def _bursts(n, rng, every_s, lo, hi, level):
    c, t = np.full(n, 99.), rng.exponential(every_s)
    while t < n * STEP_S:
        d = rng.uniform(lo, hi)
        c[int(t / STEP_S):int((t + d) / STEP_S)] = level
        t += d + rng.exponential(every_s)
    return c


def scenarios():
    f = {}
    n = int(MINUTES * 60 / STEP_S)
    t = np.arange(n) * STEP_S
    one = np.ones(n)
    def add(name):
        return lambda fn: f.__setitem__(name, fn)
    @add("strong static")
    def _(r): return Trace(56 * one, 56 * one)
    @add("weak static")
    def _(r): return Trace(45 * one, 45 * one)
    @add("very weak static")
    def _(r): return Trace(43.5 * one, 43.5 * one)
    @add("gradual separation")
    def _(r):
        d = shadow_db(n, 1, 20, r)
        return Trace(54 - 14 * t / t[-1] + d, 54 - 14 * t / t[-1] + d)
    @add("threshold oscillation")
    def _(r):
        x = 46 + 2 * np.sin(2 * np.pi * (t / 60 + r.uniform()))
        return Trace(x, x)
    @add("asymmetric 6 dB")
    def _(r): return Trace(50.5 * one, 44.5 * one)
    @add("asymmetric, shadowed")
    def _(r):
        s = shadow_db(n, 4, 20, r)
        return Trace(53 + s, 47 + s)
    @add("shadowing 6 dB")
    def _(r):
        s = shadow_db(n, 6, 20, r)
        return Trace(50 + s, 50 + s)
    @add("slow fading 1 Hz")
    def _(r): return Trace(54 + rayleigh_db(n, 1., r), 54 + rayleigh_db(n, 1., r))
    @add("fast fading 10 Hz")
    def _(r): return Trace(54 + rayleigh_db(n, 10., r), 54 + rayleigh_db(n, 10., r))
    @add("burst losses")
    def _(r): return Trace(cap(52 * one, _bursts(n, r, 4, .1, .6, 34)), cap(52 * one, _bursts(n, r, 4, .1, .6, 34)))
    @add("interference 7 s in 35 s")
    def _(r):
        i = np.where((t + r.uniform(0, 35)) % 35 < 7, 40., 99.)
        return Trace(cap(52 * one, i), cap(52 * one, i))
    @add("random interference at one end")
    def _(r): return Trace(cap(52 * one, _bursts(n, r, 25, 2, 15, 45.2)), 52 * one)
    @add("frequency offset 1200 Hz")
    def _(r): return Trace(46.5 * one, 46.5 * one, offset_hz=1200.)
    @add("clock mismatch 50 ppm")
    def _(r): return Trace(46.5 * one, 46.5 * one, ppm=50.)
    base = f["shadowing 6 dB"]
    @add("missing feedback 50 %")
    def _(r): return dataclasses.replace(base(r), fb_loss=.5)
    @add("missing feedback 100 %")
    def _(r): return dataclasses.replace(base(r), fb_loss=1.)
    @add("delayed feedback")
    def _(r): return dataclasses.replace(base(r), fb_delay=1)
    @add("corrupted feedback 20 %")
    def _(r): return dataclasses.replace(base(r), fb_corrupt=.2)
    @add("simultaneous changes")
    def _(r):
        p = r.uniform(0, 120)
        x = np.where((t + p) % 120 < 60, 54., 44.6)
        s = [(60 * k - p, "down" if k % 2 else "up", ("LR", "LR16") if k % 2 else ("HD",)) for k in range(1, 12) if 0 < 60 * k - p < 540]
        return Trace(x, x, steps=tuple(s))
    @add("reboot of either radio")
    def _(r): return Trace(51 * one, 51 * one, reboot=((200 + 20 * r.uniform(), 0), (400 + 20 * r.uniform(), 1)))
    @add("long silence, then PTT")
    def _(r):
        x = np.where((t % 240) < 120, 54., 44.8)
        return Trace(x, x, silence=((60, 150), (200, 290), (340, 430), (480, 560)))
    @add("complete loss and recovery")
    def _(r):
        x = np.where((t > 200) & (t < 320), 30., 51.)
        return Trace(x, x, steps=((320., "up", ("HD",)),))
    @add("one direction dead")
    def _(r): return Trace(50 * one, 30 * one)
    @add("one FP3 peer")
    def _(r):
        s = shadow_db(n, 4, 20, r)
        return Trace(50 + s, 50 + s, fp3_peer=True)
    return f
