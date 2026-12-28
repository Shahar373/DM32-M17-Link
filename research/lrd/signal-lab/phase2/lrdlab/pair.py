# SPDX-License-Identifier: MIT
"""The same signal recorded by an SDR (IQ) and by a DM32 (frequency samples): find how the two time axes and oscillators relate, then compare.

The SDR's IQ is run through a model of the DM32's filter and discriminator, and the two frequency tracks are correlated. That uses the SIGNAL's own changes of frequency, so:
  * it needs a modulated signal well above the FM threshold on both sides, or a very long one below it. A bare carrier has no time marks
  * the noise of two receivers is independent: samples can be compared one by one only where the signal dominates, or when both hang on one splitter
  * no common phase is ever assumed. What is compared is frequency and, block by block, coherence
Found: start difference (s), clock difference (ppm), carrier difference (Hz), I/Q orientation, and how sure the match is."""
from __future__ import annotations

import dataclasses

import numpy as np
from scipy import signal

from lrd import radio as R

from . import path as P, phase as H

FS8 = 8000


@dataclasses.dataclass
class Match:
    ok: bool
    why: str
    lag_s: float = np.nan                                    # SDR time = lag + (1 + ppm 1e-6) x DM32 time
    ppm: float = np.nan
    offset_hz: float = np.nan                                # DM32's mean frequency minus the SDR's
    inverted: bool = False                                   # True: one of the two spectra is mirrored (I and Q swapped)
    peak: float = 0.                                         # correlation peak in standard deviations of its surroundings
    similarity: float = 0.                                   # correlation coefficient after alignment
    residual_ms: float = np.nan                              # rms scatter of the pieces about the straight line
    pieces: int = 0


def as_dm32(z24, hw=P.Hw(up=1)):
    """The SDR's channel as a DM32 with a perfect discriminator would have reported it, Hz at 8 kHz."""
    return R.linear(P.receive(z24, hw))


def _soft(f, top=3000.):
    """Remove the mean and tame clicks: they are noise, private to each receiver."""
    n = FS8 // 2
    m = signal.oaconvolve(np.clip(f, np.median(f) - top, np.median(f) + top), np.ones(n) / n, "same")
    return np.clip(f - m, -top, top)


def _peak(a, b, lo=None, hi=None):
    """Correlate short a inside b -> lag of a in b (samples, fractional), sign, height in deviations."""
    r = signal.correlate(b, a, "valid" if b.size >= a.size else "full", "fft")
    if b.size >= a.size:
        c = np.r_[0, np.cumsum(b ** 2)]
        r = r / np.sqrt(np.maximum(c[a.size:] - c[:-a.size], 1e-9) * (a @ a) + 1e-9)
    base = 0
    if lo is not None:
        lo = max(0, int(lo))
        r, base = r[lo:int(hi) + 1], lo
    if r.size < 3:
        return np.nan, 0, 0., 0.
    i = int(np.abs(r).argmax())
    sd = np.sqrt(np.median(r ** 2) / .455) + 1e-12
    d = 0.
    if 0 < i < r.size - 1:
        y0, y1, y2 = np.abs(r[i - 1:i + 2])
        d = float(np.clip(.5 * (y0 - y2) / min(y0 - 2 * y1 + y2, -1e-12), -.5, .5))
    return base + i + d, int(np.sign(r[i])), float(abs(r[i]) / sd), float(r[i])


def align(fd, fi, piece=2., near=None):
    """fd: DM32 frequency samples (Hz, 8 kHz, one contiguous stretch). fi: the SDR's, from as_dm32(), covering it. near: +- s when a clock is trusted."""
    a, b = _soft(fd), _soft(fi)
    if fd.size < FS8 or fi.size < fd.size:
        return Match(False, "the SDR recording must be longer than the DM32 stretch, and that at least a second")
    n = min(a.size, int(20 * FS8))                           # over 20 s even 20 ppm shift less than 4 samples: enough to be found
    s = (a.size - n) // 2
    k, sign, h, _ = _peak(a[s:s + n], b)
    if near is not None and abs(k - s) / FS8 > near:
        return Match(False, f"the best match is {(k - s) / FS8:.2f} s away, outside the +-{near} s the clocks allow", peak=h)
    if h < 7:
        return Match(False, f"no match: the highest correlation is only {h:.1f} standard deviations. The signal has too little modulation or is too weak on one side", peak=h)
    m, t, l, w = int(piece * FS8), [], [], []
    for i in range(0, a.size - m + 1, m):
        c = i + k - s
        q, g, e, _ = _peak(a[i:i + m], b, c - 40 - abs(i - s) * 5e-5, c + 40 + abs(i - s) * 5e-5)
        if g == sign and e > 4 and np.isfinite(q):
            t.append((i + m / 2) / FS8)
            l.append((q - i) / FS8)
            w.append(min(e, 30.))
    t, l, w = map(np.array, (t, l, w))
    if t.size < 3:
        return Match(True, "found, but too short or too weak for a clock difference", (k - s) / FS8, 0., inverted=sign < 0, peak=h, pieces=int(t.size))
    good = np.ones(t.size, bool)
    for _ in range(4):
        p = np.polyfit(t[good], l[good], 1, w=w[good])
        r = l - np.polyval(p, t)
        good = np.abs(r) < max(3 * 1.48 * np.median(np.abs(r[good])), 2e-5)
        if good.sum() < 3:
            return Match(False, "the pieces do not lie on a line: a gap, or not the same signal", peak=h)
    out = Match(True, "", float(p[1]), float(p[0] * 1e6), inverted=sign < 0, peak=h, residual_ms=float(np.sqrt(np.mean(r[good] ** 2)) * 1e3), pieces=int(good.sum()))
    g = resample(fi, fd.size, out)
    v = np.isfinite(g)
    out.offset_hz = float(np.median(fd[v] - sign * g[v]))
    out.similarity = float(np.corrcoef(_soft(fd[v]), sign * _soft(g[v]))[0, 1])
    return out


def resample(y, n, m: Match):
    """The SDR's samples at the DM32's sample times (nan outside)."""
    t = (m.lag_s + np.arange(n) / FS8 * (1 + m.ppm * 1e-6)) * FS8
    f = np.interp(t, np.arange(y.size), y.real) + (1j * np.interp(t, np.arange(y.size), y.imag) if np.iscomplexobj(y) else 0)
    f[(t < 0) | (t > y.size - 1)] = np.nan
    return f


def compare(x, z24, counts=5.8, seconds=(.03, .06), one_antenna=False):
    """DM32 samples and the SDR channel -> alignment and what may be said. one_antenna: both receivers on a splitter."""
    fd, fi = H.hertz(x, counts), as_dm32(z24)
    m = align(fd, fi)
    out = dict(match=dataclasses.asdict(m), one_antenna=one_antenna, allowed=[], refused=[])
    if not m.ok:
        out["refused"].append("everything: the recordings could not be matched")
        return out
    g = resample(fi, fd.size, m)
    v = np.isfinite(g)
    s = -1 if m.inverted else 1
    d = _soft(fd[v]) - s * _soft(g[v])
    f, pa = signal.welch(_soft(fd[v]), FS8, nperseg=1024)
    _, pb = signal.welch(s * _soft(g[v]), FS8, nperseg=1024)
    _, pab = signal.csd(s * _soft(g[v]), _soft(fd[v]), FS8, nperseg=1024)
    coh = np.abs(pab) ** 2 / (pa * pb + 1e-30)
    tf = np.abs(pab) / (pb + 1e-30)                          # DM32 over SDR, trusted where the coherence is high
    out.update(f=f, response_db=20 * np.log10(tf + 1e-9), coherence=coh, difference_rms_hz=float(np.sqrt(np.mean(d ** 2))), signal_rms_hz=float(np.std(_soft(g[v]))))
    sel = (f >= 100) & (f <= 1500) & (coh > .5)
    if sel.sum() >= 5:
        w = coh[sel] / (1 - coh[sel] + 1e-3) * pb[sel]
        out["gain"] = float(np.sum(w * tf[sel]) / np.sum(w))                  # against the counts per Hz assumed
        out["gain_sd"] = float(np.sqrt(np.sum(w ** 2 * (1 - coh[sel]) / (2 * coh[sel] * max(1, d.size / 1024)) * tf[sel] ** 2)) / np.sum(w))
        out["allowed"].append("gain and frequency response of the DM32 against the SDR, where the coherence is high")
    ud, ui = np.exp(2j * np.pi * np.cumsum(fd[v] - m.offset_hz) / FS8), np.exp(2j * np.pi * s * np.cumsum(g[v]) / FS8)
    out["coherence_by_time"] = [(T, float(np.mean(np.abs(H.blocks(ud * np.conj(ui), int(T * FS8)).mean(1))))) for T in seconds]
    out["allowed"].append("whether the DM32's rebuilt phase follows the SDR's, block by block (coherence; no common phase assumed)")
    if one_antenna:
        out["allowed"].append("level against level: both saw the same signal and, with a splitter, comparable noise")
    else:
        out["refused"].append("sensitivity of one receiver against the other: separate antennas see different levels, fading and interference")
        out["refused"].append("noise sample by sample: the noise of two receivers is independent")
    return out
