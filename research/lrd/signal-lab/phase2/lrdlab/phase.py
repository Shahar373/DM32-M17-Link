# SPDX-License-Identifier: MIT
"""Does the running sum of the frequency samples behave like the phase of the received signal? Measures that need no knowledge of the level.

  growth   a steady tone's energy over the noise doubles (3.0 dB) with every doubling of the integration time, if the phase is intact. Phase that wanders
           makes it grow less. Nothing about level, distance or gain setting has to be known.
  steps    a noise click on a carrier is one whole turn. Single clicks can be measured: phase after minus phase before. Whole turns -> 1.00
  scale    the factor on the frequency samples at which tones hold together best. For whole-turn clicks it is the true gain of the radio, found without a generator"""
from __future__ import annotations

import numpy as np

from lrd import radio as R

FS8 = 8000


def hertz(x, counts=5.8, level=True):
    """DM32 samples -> Hz, with the contract's audio response undone and gain one at zero frequency."""
    f = np.asarray(x, float) / counts
    return np.convolve(f, R.equaliser(), "same") if level else f


def turn(f, fs=FS8):
    """Frequency -> phase in turns, the mean frequency removed (it only moves the carrier)."""
    return np.cumsum(f - np.mean(f)) / fs


def blocks(z, n):
    return z[:z.size // n * n].reshape(-1, n)


def line(z, seconds, fs=FS8, span=1500., pad=4):
    """Per block of `seconds`: strongest tone within +-span, its power over the noise density per Hz x block. -> (snr linear mean, per block peak Hz, ratio)
    The ratio peak / (median / ln 2) is an energy detector's Es/N0 + 1 for a tone; without a tone it is ln(bins) or so."""
    n = int(round(seconds * fs))
    b = blocks(z, n)
    if not len(b):
        return np.nan, np.zeros(0), np.zeros(0)
    m = int(2 ** np.ceil(np.log2(n * pad)))
    F = np.abs(np.fft.fft(b, m, axis=1)) ** 2
    f = np.fft.fftfreq(m, 1 / fs)
    ok = np.abs(f) <= span
    P, f = F[:, ok], f[ok]
    q = np.median(P, 1) / np.log(2)
    i = P.argmax(1)
    r = P[np.arange(len(P)), i] / np.maximum(q, 1e-30)
    return float(r.mean()), f[i], r


def held(z, seconds, f0, fs=FS8):
    """Energy at a known, slowly moving frequency f0 (array: Hz at each sample, or number) over the noise beside it. -> Es/N0, linear, less the noise's own share"""
    n = int(round(seconds * fs))
    w = z * np.exp(-2j * np.pi * np.cumsum(np.broadcast_to(f0, z.shape)) / fs)
    b = blocks(w, n)
    k = np.r_[-20:-5, 6:21]
    e = np.exp(-2j * np.pi * np.outer(np.arange(n), k) / n)
    s, q = np.abs(b.sum(1)) ** 2, (np.abs(b @ e) ** 2).mean()
    return float(s.mean() / q - 1), s / q


def follow(z, fs=FS8, seconds=.25, span=1500.):
    """Carrier of a steady or slowly drifting tone, by blocks: strongest line, outliers dropped, smoothed by a straight or gently curved fit. -> Hz per sample, spread Hz, share of blocks that agree"""
    _, f, r = line(z, seconds, fs, span, 8)
    t = (np.arange(f.size) + .5) * seconds
    if f.size < 4:
        return np.zeros(z.size), np.nan, 0.
    c, good = np.median(f), None
    p = np.array([0., 0., c])
    for tol in (60., 12., 6.):
        good = np.abs(f - np.polyval(p, t)) < tol
        if good.sum() < max(4, .3 * f.size):
            return np.full(z.size, c), np.nan, float(good.mean())
        p = np.polyfit(t[good], f[good], 2 if good.sum() > 12 else 1)
        p = np.r_[np.zeros(3 - p.size), p]
    return np.polyval(p, np.arange(z.size) / fs), float(np.std(f[good] - np.polyval(p, t[good]))), float(good.mean())


def growth(z, times=(.015, .03, .06, .12), fs=FS8, f0=None):
    """-> list of (seconds, Es/N0 dB) along the followed carrier, and the deficit in dB between the first and last time against 3 dB per doubling."""
    f = follow(z, fs)[0] if f0 is None else f0
    e = [max(held(z, T, f, fs)[0], 1e-3) for T in times]
    d = 10 * np.log10(e)
    return [(T, float(v)) for T, v in zip(times, d)], float(10 * np.log10(times[-1] / times[0]) - (d[-1] - d[0]))


def steps(f, fs=FS8, around=.0015, gap=.0006, apart=.0045, thr=.6):
    """Single clicks on a carrier: size in turns of each step of the phase, whole clicks only (nothing else within `apart`).
    The phase before and after is a straight line fitted with the local slope of the carrier. -> sizes (signed), times"""
    p = turn(f, fs)
    k = np.ones(int(fs * 1.)) / int(fs * 1.)
    if p.size < 3 * k.size:
        return np.zeros(0), np.zeros(0)
    n, g = int(around * fs), int(gap * fs)
    c = np.r_[0, np.cumsum(p)]
    i = np.arange(n + g, p.size - n - g)
    a = (c[i - g] - c[i - g - n]) / n                                           # mean of n samples ending g before
    b = (c[i + g + n] - c[i + g]) / n
    slow = np.convolve(np.pad(np.gradient(p), k.size // 2, "edge"), k, "same")[k.size // 2:k.size // 2 + p.size]    # carrier: turns per sample over a second
    s = b - a - slow[i] * (n + 2 * g)
    m, w = np.abs(s), int(apart * fs)
    out, at, j = [], [], 0
    hot = np.flatnonzero(m > thr)
    while j < hot.size:
        q = j
        while q + 1 < hot.size and hot[q + 1] - hot[q] <= w:
            q += 1
        seg = slice(hot[j], hot[q] + 1)
        if hot[q] - hot[j] <= n + 2 * g:                                       # one step, not a pile
            top = np.sort(np.abs(s[seg]))[::-1][:max(3, (2 * g) // 2)]
            out.append(float(np.median(top) * np.sign(s[seg][np.argmax(np.abs(s[seg]))])))
            at.append(float(i[(hot[j] + hot[q]) // 2] / fs))
        j = q + 1
    return np.array(out), np.array(at)


def scale(f, fs=FS8, seconds=.12, s=np.arange(.88, 1.1201, .01), ref=0.):
    """Factor on the frequency samples at which tones of `seconds` hold together best -> (best factor, curve in dB over the noise)."""
    p, q = 2 * np.pi * turn(f, fs), 2 * np.pi * turn(np.broadcast_to(ref, f.shape), fs)
    v = np.array([line(np.exp(1j * (a * p - q)), seconds, fs)[0] for a in s])
    i = int(np.clip(v.argmax(), 1, s.size - 2))
    y0, y1, y2 = v[i - 1:i + 2]
    d = .5 * (y0 - y2) / min(y0 - 2 * y1 + y2, -1e-12)
    return float(s[i] + np.clip(d, -1, 1) * (s[1] - s[0])), 10 * np.log10(v), s


def rebuild(x, counts=5.8, gain=1.):
    """The LRD-M receiver's front: samples -> phase -> unit vectors."""
    return np.exp(2j * np.pi * turn(hertz(x, counts) * gain))


def carrier(f, fs=FS8, ref=0.):
    """Everything a steady tone in the samples can tell. f: Hz, one contiguous stretch. ref: a known modulation in Hz, taken off after scaling. -> dict; found is False when no steady tone is there.
    deficit_db: what 120 ms gain less than they should over 15 ms, at the best scale; near 0 = phase intact."""
    if f.size < 4.5 * fs:
        return dict(found=False, why="shorter than 4.5 s")
    u = np.exp(2j * np.pi * turn(f - ref, fs))
    f0, spread, agree = follow(u, fs)
    r = line(u, .25, fs)[0]
    if (agree < .5 or r < 14) and np.ndim(ref) == 0:
        return dict(found=False, why="no steady tone", agree=agree, line=float(r))
    g, curve, s = scale(f, fs, ref=ref)
    if not s[0] + .015 < g < s[-1] - .015:
        g_ok = False
        g = 1.
    else:
        g_ok = bool(curve.max() - curve[[0, -1]].max() > .25)
    v = np.exp(2j * np.pi * turn(f * g - ref, fs))
    f1, spread, agree = follow(v, fs)
    if not np.isfinite(spread) or agree < .5 or line(v, .25, fs)[0] < 14:
        return dict(found=False, why="no steady tone at any scale after rescaling", agree=agree, line=float(r))
    e, d = growth(v, fs=fs, f0=f1)
    e1, d1 = growth(u, fs=fs, f0=f0)
    if d1 < d:                                                                # with few clicks left (41 to 44 dB-Hz) the search can settle on a wrong scale: what the samples show as they are counts then
        g, g_ok, v, f1, e, d = 1., False, u, f0, e1, d1
    n, half = v.size // 2, []
    for a, b in ((0, n), (n, 2 * n)):                                         # the two halves alone: how repeatable is it?
        half.append(growth(v[a:b], fs=fs, f0=f1[a:b])[1])
    t = np.arange(f1.size) / fs
    return dict(found=True, scale=g, scale_known=g_ok, scale_curve=[s.tolist(), curve.tolist()], deficit_db=d, deficit_halves=half, deficit_unscaled_db=d1, growth=e, growth_unscaled=e1, cn0_dbhz=float(e[0][1] - 10 * np.log10(e[0][0])),
                offset_hz=float(np.mean(f) + f1.mean()), drift_hz_s=float(np.polyfit(t[::800], f1[::800], 1)[0]), wander_hz=spread, agree=agree)
