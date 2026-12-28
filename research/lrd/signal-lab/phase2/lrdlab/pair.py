# SPDX-License-Identifier: MIT
"""The same signal recorded by an SDR (IQ) and by a DM32 (frequency samples): how do their clocks and oscillators relate, and does the DM32's rebuilt phase
follow the signal's true phase?

  1 coarse   a picture of each recording, time against frequency, shifted over the other until they fit. Works far below the FM threshold, needs no common
             phase, start, tuning or level. A steady carrier has no time marks and is refused (the carrier test in phase.py needs no alignment anyway)
  2 fine     in pieces of 2 s: the DM32's rebuilt signal times the SDR's, conjugated, over a grid of small shifts. In each block of 0.25 s the phase between the two
             is free: they have independent oscillators and separate paths, a common phase is never assumed
  3 fit      lag and offset of the pieces against time -> start, clock difference, carrier difference and its drift
  4 compare  the SDR's phase takes the modulation off the DM32's rebuilt signal. What is left is a steady carrier, and phase.carrier() judges it
The noise of two receivers is independent. With one antenna and a splitter part of it is common, and then coherence says less: see `one_antenna`."""
from __future__ import annotations

import dataclasses

import numpy as np
from scipy import fft, signal

from . import phase as H

FS8 = 8000
WIN, HOP, NF = 320, 40, 640                                  # 40 ms windows every 5 ms, 12.5 Hz a bin


@dataclasses.dataclass
class Match:
    ok: bool
    why: str = ""
    lag_s: float = float("nan")                              # SDR time = lag + (1 + ppm 1e-6) x DM32 time
    ppm: float = float("nan")                                # SDR's clock against the DM32's
    ppm_sd: float = float("nan")
    offset_hz: float = float("nan")                          # DM32's carrier minus the SDR's at the DM32's first sample
    offset_drift_hz_s: float = float("nan")
    inverted: bool = False                                   # one spectrum is mirrored: DM32 polarity, or I and Q swapped
    peak: float = 0.                                         # height of the coarse match in standard deviations
    residual_ms: float = float("nan")                        # scatter of the pieces about the line
    pieces: int = 0


def picture(u, top=1600.):
    w = np.lib.stride_tricks.sliding_window_view(u, WIN)[::HOP]
    k = int(top / FS8 * NF)
    p = np.empty((len(w), 2 * k + 1), np.float32)
    h = np.hanning(WIN)
    for i in range(0, len(w), 2000):
        F = np.abs(np.fft.fft(w[i:i + 2000] * h, NF, axis=1)) ** 2
        F = np.concatenate([F[:, -k:], F[:, :k + 1]], 1)
        p[i:i + 2000] = np.minimum(F / (np.median(F, 1, keepdims=True) + 1e-12), 30.)              # each moment by its own noise; one loud moment must not decide
    p -= p.mean(1, keepdims=True)
    return p


def coarse(ud, zi):
    """-> (lag s, offset Hz, inverted, height)"""
    a, b = picture(ud), picture(zi)
    m, k = a.shape
    n = fft.next_fast_len(m + b.shape[0], True)
    q = int(2 ** np.ceil(np.log2(2 * k)))
    B, best = np.fft.rfft2(b, (n, q)), None
    for inv in (False, True):
        r = np.fft.irfft2(np.fft.rfft2(a[:, ::-1] if inv else a, (n, q)).conj() * B, (n, q))
        lo, hi = -m // 2, b.shape[0] - m // 2                                                    # at least half of the DM32's stretch inside the SDR's
        r = np.roll(r, -lo, 0)[:hi - lo]
        i, j = np.unravel_index(r.argmax(), r.shape)
        sd = np.sqrt(np.median(r ** 2) / .455) + 1e-12
        f = j if j < q // 2 else j - q
        v = (float(r[i, j] / sd), (i + lo) * HOP / FS8, -f * FS8 / NF, inv)
        best = v if best is None or v[0] > best[0] else best
    return best[1], best[2], best[3], best[0]


def _at(z, t):
    """z (8 kHz) at times t: straight lines between samples of the four times finer signal are good to -50 dB here"""
    x = t * FS8
    i = np.clip(np.floor(x).astype(int), 1, z.size - 3)
    d = x - i
    a, b, c, e = z[i - 1], z[i], z[i + 1], z[i + 2]
    out = b + .5 * d * (c - a + d * (2 * a - 5 * b + 4 * c - e + d * (3 * (b - c) + e - a)))
    out[(x < 1) | (x > z.size - 3)] = 0
    return out


def align(ud, zi, piece=2., block=.25, near=None):
    """ud: the DM32's rebuilt unit vectors, zi: the SDR's channel, both 8 kHz, zi narrowed to about +-600 Hz around the signal for the fine step"""
    if min(ud.size, zi.size) < 4 * FS8:
        return Match(False, "both recordings must be at least 4 s long")
    lag, off, inv, h = coarse(ud, zi)
    if h < 9:
        return Match(False, f"no match: the best fit stands only {h:.1f} standard deviations out (9 needed). Too weak on one side, too little modulation, or not the same signal", peak=h)
    if near is not None and abs(lag) > near:
        return Match(False, f"the best fit is {lag:.2f} s away, outside the +-{near} s allowed", peak=h)
    u = ud.conj() if inv else ud
    n, m = int(piece * FS8), int(block * FS8)
    grid = np.arange(-9, 9.01, .5) / 1e3
    T, L, F, S, flat = [], [], [], [], []
    slope = 0.
    for s in range(0, u.size - n + 1, n):
        t = np.arange(s, s + n) / FS8
        c0 = lag + slope * t[n // 2]
        if t[0] + c0 < .02 or (t[-1] + c0) * FS8 > zi.size - 200:
            continue

        def score(ds, f0, span):
            q = []
            for d in ds:
                p = u[s:s + n] * _at(zi, t + c0 + d).conj() * np.exp(-2j * np.pi * f0 * t)
                G = np.abs(np.fft.fft(p.reshape(-1, m), 4 * m, axis=1)) ** 2
                G = G.sum(0)
                q.append(np.concatenate([G[G.size - span:], G[:span + 1]]))
            return np.array(q)
        q = score(grid, off, 15)
        i, j = np.unravel_index(q.argmax(), q.shape)
        base = np.median(q)
        if q[i, j] < 2.5 * base:
            continue
        flat.append(float((min(q[0, j], q[-1, j]) - base) / (q[i, j] - base)))
        f1 = off + (j - 15) / (4 * block)
        d = grid[i]
        for wide in (.25e-3, .1e-3, .1e-3):                                                      # lag and offset in turn: an error in one moves the other
            y = np.sqrt(score([d], f1, 1)[0])
            f1 += peak3(*y) / (4 * block)
            g = d + np.arange(-3, 4) * wide
            c = np.polyfit(g - d, np.sqrt(score(g, f1, 0)[:, 0]), 2)
            d += float(np.clip(-c[1] / (2 * c[0]), g[0] - d, g[-1] - d)) if c[0] < 0 else 0.
        T.append(t[n // 2])
        L.append(c0 + d)
        F.append(f1)
        S.append(q[i, j] / base)
    T, L, F, S = map(np.array, (T, L, F, S))
    if T.size < 2:
        return Match(False, "the pictures fit, but no piece of 2 s holds together: the DM32's phase does not follow the signal, or the match is false", lag, offset_hz=off, inverted=inv, peak=h, pieces=int(T.size))
    if np.median(flat) > .8:
        return Match(False, "a steady carrier has no time marks: the two recordings cannot be placed against each other. Use the carrier test on each", offset_hz=float(np.median(F)), inverted=inv, peak=h, pieces=int(T.size))
    good = np.abs(L - np.median(L)) < 5e-3
    p = [0., float(np.median(L[good]))]
    for _ in range(5):
        if good.sum() >= 4:
            p = np.polyfit(T[good], L[good], 1)
        r = L - np.polyval(p, T)
        good = np.abs(r) < min(max(4 * 1.48 * np.median(np.abs(r[good])), 5e-5), 2e-3) if good.any() else good
    if good.sum() < max(2, .6 * T.size) or np.sqrt(np.mean(r[good] ** 2)) > 1e-3:               # pieces of a false match lie anywhere within +-9 ms; two messages with the same start agree only there
        return Match(False, f"alike in places, but only {int(good.sum())} of {T.size} pieces agree on the time: not the same transmission, or too weak", lag, offset_hz=off, inverted=inv, peak=h, pieces=int(good.sum()))
    out = Match(True, "" if good.sum() >= 4 else "too short for a clock difference", float(p[1]), float(p[0] * 1e6), inverted=inv, peak=h, residual_ms=float(np.sqrt(np.mean(r[good] ** 2)) * 1e3), pieces=int(good.sum()))
    if good.sum() >= 4:
        out.ppm_sd = float(r[good].std(ddof=2) / np.sqrt(((T[good] - T[good].mean()) ** 2).sum()) * 1e6)
        v = np.polyfit(T[good], F[good], 1)
        out.offset_hz, out.offset_drift_hz_s = float(v[1]), float(v[0])
    else:
        out.offset_hz, out.ppm = float(np.median(F[good])), float("nan")
    return out


def peak3(a, b, c):
    d = a - 2 * b + c
    return float(np.clip(.5 * (a - c) / d, -.5, .5)) if d < 0 else 0.


def compare(x, z24, counts=5.85, one_antenna=False, near=None):
    """DM32 samples (one contiguous stretch) and the SDR's channel at 24 kHz -> alignment, and what may be said from it"""
    f = H.hertz(x, counts)
    u = np.exp(2j * np.pi * H.turn(f))
    z = signal.resample_poly(z24, 1, 3, window=("kaiser", 8.))
    m = align(u, z, near=near)
    m_abs = dataclasses.asdict(m)
    m_abs["offset_hz"] = m.offset_hz + float(f.mean()) * (-1 if m.inverted else 1)              # turn() took the mean away: put it back
    out = dict(match=m_abs, one_antenna=one_antenna, allowed=[], refused=[])
    if not one_antenna:
        out["refused"] += ["sensitivity of one receiver against the other: separate antennas see different levels, fading and interference", "noise sample by sample: the noise of two receivers is independent"]
    if not m.ok:
        out["refused"].insert(0, "everything else: the recordings could not be matched")
        return out
    t = np.arange(x.size) / FS8
    ppm = 0. if np.isnan(m.ppm) else m.ppm
    ts = m.lag_s + t * (1 + ppm * 1e-6)
    s = -1 if m.inverted else 1
    # the carrier under the modulation: DM32's signal times the SDR's phase
    lp = signal.firwin(161, 500, fs=FS8)
    c = np.exp(2j * np.pi * s * (m.offset_hz * t + .5 * float(np.nan_to_num(m.offset_drift_hz_s)) * t ** 2))
    zi = _at(z, ts)
    zc = _at(signal.oaconvolve(z, lp, "same"), ts)
    ref = zc / (np.abs(zc) + 1e-12)
    inside = np.flatnonzero(np.abs(zi) > 0)
    a, b = inside[0], inside[-1] + 1
    ref = ref.conj() if m.inverted else ref
    fr = np.diff(np.unwrap(np.angle(ref[a:b])), prepend=np.angle(ref[a])) * FS8 / (2 * np.pi)   # the modulation as the SDR saw it, in Hz
    # moving: where is the signal on? where the narrowed SDR signal keeps its frequency
    e = np.abs(signal.oaconvolve(u[a:b] * ref[a:b].conj() * c[a:b].conj(), np.ones(960) / 960, "same"))
    on = signal.medfilt((e > .5 * np.percentile(e, 90)).astype(float), 4001) > .5
    d = np.diff(np.r_[0, on.astype(int), 0])
    seg = max(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)), key=lambda v: v[1] - v[0], default=(0, 0))
    out["signal_s"] = [float(seg[0] + a) / FS8, float(seg[1] + a) / FS8]
    if seg[1] - seg[0] > 4.5 * FS8:
        q = slice(a + seg[0], a + seg[1])
        r = H.carrier(f[q], ref=fr[seg[0]:seg[1]])
        r["reference_cn0_dbhz"] = _level(z, m, seg, a)
        out["phase"] = r
        out["allowed"].append("whether the DM32's rebuilt phase follows the signal's, with the modulation taken off by the SDR (no common phase assumed)")
    else:
        out["refused"].append("the DM32's phase: no stretch of 4.5 s in which both recordings carry the same signal")
    # frequency response where the signal is strong enough on both sides
    g = np.diff(np.unwrap(np.angle(zi[a:b] + 1e-12)), prepend=0) * FS8 / (2 * np.pi) * s
    y = f[a:b] - f[a:b].mean()
    w = dict(fs=FS8, nperseg=1024)
    F, pa = signal.welch(y, **w)
    _, pb = signal.welch(g, **w)
    _, pab = signal.csd(g, y, **w)
    coh = np.abs(pab) ** 2 / (pa * pb + 1e-30)
    tf = np.abs(pab) / (pb + 1e-30)
    out.update(f=F.tolist(), response_db=(20 * np.log10(tf + 1e-9)).tolist(), coherence=coh.tolist())
    k = (F >= 60) & (F <= 1500) & (coh > .7)
    if k.sum() >= 4:
        v = coh[k] / (1 - coh[k] + 1e-3) * pb[k]
        out["gain"] = float(np.sum(v * tf[k]) / v.sum())
        out["gain_band_hz"] = [float(F[k][0]), float(F[k][-1])]
        out["allowed"].append("gain and frequency response of the DM32 against the SDR where their coherence is high")
    else:
        out["refused"].append("frequency response sample by sample: the signal is not strong enough on both sides")
    # two messages of one mode share their sync tones and fit in time: only a phase or a modulation that both carry shows one transmission
    out["same"] = bool(out.get("phase", {}).get("found") or "gain" in out)
    if not out["same"]:
        out["refused"].insert(0, "whether this is one transmission: the recordings fit in time, but no modulation or phase common to both was found")
    if one_antenna:
        out["allowed"].append("level against level: both saw the same signal")
    return out


def _level(z, m, seg, a):
    """C/N0 of the SDR's own copy, by its strongest line in 15 ms blocks: how good a reference is it?"""
    i = int((seg[0] + a) + m.lag_s * FS8)
    y = z[max(0, i):i + seg[1] - seg[0]]
    r = H.line(y, .015)[0]
    return float(10 * np.log10(max(r - 1, 1e-3) / .015))
