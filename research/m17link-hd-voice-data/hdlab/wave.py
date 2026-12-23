# SPDX-License-Identifier: MIT
"""Constant-envelope FSK waveforms, impairments and two receiver front ends, as samples only.

Receivers:
  * "sdr":  channel filter matched to the waveform, discriminator, matched filter at full rate (what an RSP1B host can do)
  * "dm32": the RF chip's channel filter (12.5 or 25 kHz setting), discriminator, then the HR_C7000 receive copy: 8 kHz sampling behind
            the response measured upstream (docs/spec/m17.md 5.4). The channel filter's exact shape is not published: ASSUMED."""
from __future__ import annotations

import dataclasses
import functools

import numpy as np
from scipy import signal

MAP4 = np.array([1.0, 3.0, -1.0, -3.0])          # dibit 00 +1, 01 +3, 10 -1, 11 -3 (M17 and DMR)
TAP_HZ = [0, 100, 1000, 2000, 2500, 3000, 3300, 3600, 3900, 4000]
TAP_DB = [0.6, 0.6, 0.0, -0.1, -1.4, -4.1, -12.4, -32.8, -50, -60]     # measured upstream on one HR_C7000 to 3.6 kHz; beyond: assumed
DM32_IF_HZ = {12.5: 5000.0, 25.0: 9000.0}        # one-sided -6 dB, ASSUMED (typical for the setting; the FD6818's is not published)
LEAD = 16


@dataclasses.dataclass(frozen=True)
class Wave:
    name: str
    rs: int                    # symbols/s on air
    levels: int                # 2 or 4
    dev: float                 # outer deviation, Hz
    shape: str = "rrc"         # rrc | gauss
    param: float = 0.5         # roll-off or BT
    repeat: int = 1            # each data symbol sent this many times (the DM32 way to halve the rate)
    osr: int = 0

    @property
    def os(self):
        return self.osr or max(4, int(np.ceil(48000 / self.rs / 2) * 2))

    @property
    def fs(self):
        return self.rs * self.os

    @property
    def gross(self):
        return self.rs / self.repeat * (1 if self.levels == 2 else 2)


@functools.cache
def pulse(shape, param, os, span=8):
    t = (np.arange(-span * os, span * os + 1)) / os
    if shape == "gauss":
        s = np.sqrt(np.log(2)) / (2 * np.pi * param)
        h = np.exp(-t ** 2 / (2 * s ** 2))
        h = np.convolve(h, np.ones(os))[os // 2:os // 2 + t.size]
        return h / h.sum() * os
    a = param
    with np.errstate(divide="ignore", invalid="ignore"):
        h = (np.sin(np.pi * t * (1 - a)) + 4 * a * t * np.cos(np.pi * t * (1 + a))) / (np.pi * t * (1 - (4 * a * t) ** 2))
    h[np.isclose(t, 0)] = 1 - a + 4 * a / np.pi
    h[np.isclose(np.abs(t), 1 / (4 * a))] = a / np.sqrt(2) * ((1 + 2 / np.pi) * np.sin(np.pi / 4 / a) + (1 - 2 / np.pi) * np.cos(np.pi / 4 / a))
    return h / h.sum() * os


def bits_to_symbols(b, levels):
    b = np.asarray(b, np.int64).ravel()
    return MAP4[b[0::2] * 2 + b[1::2]] if levels == 4 else 3.0 - 6.0 * b


def modulate(sym, w: Wave):
    """Symbols (+-1, +-3) -> complex baseband of constant envelope at w.fs, LEAD symbols of idle on both sides."""
    s = np.repeat(np.asarray(sym, float), w.repeat)
    idle = np.tile([3.0, -3.0], LEAD // 2)
    s = np.concatenate([idle, s, idle])
    x = np.zeros(s.size * w.os)
    x[w.os // 2::w.os] = s
    f = signal.fftconvolve(x, pulse(w.shape, w.param, w.os), "same") * w.dev / 3
    return np.exp(2j * np.pi * np.cumsum(f) / w.fs).astype(np.complex64)


def add_noise(z, fs, cn0_db, rng):
    """cn0_db: carrier to noise density, dB-Hz, for a unit-power carrier."""
    sd = np.sqrt(fs / 10 ** (cn0_db / 10) / 2)
    return z + (rng.normal(0, sd, z.size) + 1j * rng.normal(0, sd, z.size)).astype(np.complex64)


def fading(n, fs, doppler, rng, k_db=None):
    """Flat Rayleigh (or Rician) gain, unit mean power: a sum of 32 sinusoids with Clarke's angles."""
    m = max(2, int(n / fs * max(200.0, doppler * 16)) + 2)
    t = np.linspace(0, n / fs, m)
    th, ph = rng.uniform(0, 2 * np.pi, (2, 32))
    g = np.exp(1j * (2 * np.pi * doppler * np.cos(th)[:, None] * t + ph[:, None])).sum(0) / np.sqrt(32)
    if k_db is not None:
        k = 10 ** (k_db / 10)
        g = np.sqrt(k / (k + 1)) + g * np.sqrt(1 / (k + 1))
    x = np.arange(n) / n * (m - 1)
    return np.interp(x, np.arange(m), g.real) + 1j * np.interp(x, np.arange(m), g.imag)


@functools.cache
def _lp(fc, fs, taps):
    return signal.firwin(taps, fc, fs=fs, window=("kaiser", 6)).astype(np.float32)


def _chan(z, fs, fc):
    n = int(min(801, 6 * fs / fc)) | 1
    return signal.fftconvolve(z, _lp(min(fc, .49 * fs), fs, n), "same") if fc < .45 * fs else z


def disc(z, fs):
    d = np.empty(z.size)
    d[0] = 0
    d[1:] = np.angle(z[1:] * np.conj(z[:-1])) * fs / (2 * np.pi)
    return d


def sdr_filter_hz(w):
    return 0.95 * w.dev + 0.45 * w.rs * (1 if w.repeat == 1 else 0.7)


@functools.cache
def _tap_fir(fs):
    n = int(fs / 8000 * 80) | 1
    f = np.r_[TAP_HZ, fs / 2]
    return signal.firwin2(n, f, 10 ** (np.r_[TAP_DB, -80] / 20), fs=fs)


def demod(z, w: Wave, nsym, rx="sdr", channel=12.5, phase=0.0, ppm=0.0, skew=0.0):
    """Soft symbols in units of levels (+-1, +-3), ideal symbol timing (a receiver's sync fit adds a small loss).
    ppm: symbol clock mismatch, re-timed every 192 symbols as a frame sync does; skew: fixed timing error in symbols."""
    if rx == "sdr":
        d = disc(_chan(z, w.fs, sdr_filter_hz(w)), w.fs)
        h = pulse(w.shape, w.param, w.os) if w.shape == "rrc" else pulse("gauss", 0.7, w.os)
        if w.repeat > 1:
            h = np.convolve(h, np.r_[np.ones(w.os), np.zeros(0)])[w.os // 2:-(w.os // 2) or None]
        y = signal.fftconvolve(d, h / h.sum(), "same")
        fs = float(w.fs)
        t0 = 0.0
    else:
        d = disc(_chan(z, w.fs, DM32_IF_HZ[channel]), w.fs)
        d = np.clip(d, -5650, 5650) if channel == 25.0 else d       # 5.8 counts per Hz against a 16-bit copy
        d = signal.fftconvolve(d, _tap_fir(w.fs), "same")
        t8 = np.arange(int(d.size / w.fs * 8000) - 2) / 8000 + phase / 8000
        x8 = np.interp(t8 * w.fs, np.arange(d.size), d)
        up = 6
        x = signal.resample_poly(x8, up, 1)                          # the soft modem's interpolator, idealised
        fs, t0 = 8000.0 * up, phase / 8000
        # a receive filter for the symbol, short, as a fixed-point part would run it
        a = 0.2 if w.shape == "rrc" else 0.5
        osf = fs / w.rs
        t = np.arange(-int(4 * osf), int(4 * osf) + 1) / osf
        g = np.interp(t, np.arange(-8 * 64, 8 * 64 + 1) / 64, pulse("rrc", a, 64))
        if w.repeat > 1:
            g = np.convolve(g, np.ones(int(round(osf * w.repeat))), "same")
        y = signal.fftconvolve(x, g / g.sum(), "same")
    i = np.arange(nsym) * w.repeat
    centre = (LEAD + w.repeat / 2 + i + (i % 192) * ppm * 1e-6 + skew) / w.rs
    s = np.interp((centre - t0) * fs, np.arange(y.size), y)
    return s


def genie_level(s, sym):
    """Gain and offset by least squares against the sent symbols (a real receiver gets them from the sync words)."""
    a = np.stack([sym, np.ones_like(sym)], 1)
    g, o = np.linalg.lstsq(a, s, rcond=None)[0]
    return (s - o) / g


def llr(s, levels):
    """Max-log bit metrics from level-normalised symbols, in bit order (positive = bit 0)."""
    if levels == 2:
        return s
    out = np.empty(s.size * 2)
    out[0::2] = np.where(np.abs(s) > 2, 2 * np.abs(s) - 2, np.abs(s)) * np.sign(s)
    out[1::2] = 2 - np.abs(s)
    return out


def run(bits, w: Wave, cn0_db, rng, rx="sdr", channel=12.5, cfo=0.0, doppler=0.0, k_db=None, aci=None, ppm=0.0, skew=0.0):
    """Bits through the waveform and channel -> (LLRs, raw bit error rate). aci: (offset Hz, relative dB) of a like interferer."""
    sym = bits_to_symbols(bits, w.levels)
    z = modulate(sym, w)
    if doppler:
        z = z * fading(z.size, w.fs, doppler, rng, k_db)
    if aci:
        other = modulate(bits_to_symbols(rng.integers(0, 2, bits.size), w.levels), w)
        z = z + 10 ** (aci[1] / 20) * other[:z.size] * np.exp(2j * np.pi * aci[0] * np.arange(z.size) / w.fs)
    if cfo:
        z = z * np.exp(2j * np.pi * cfo * np.arange(z.size) / w.fs)
    if cn0_db is not None:
        z = add_noise(z, w.fs, cn0_db, rng)
    s = genie_level(demod(z.astype(np.complex64), w, sym.size, rx, channel, rng.uniform(0, 1) if rx == "dm32" else 0.0, ppm, skew), sym)
    L = llr(s, w.levels)
    return L, float(np.mean((L < 0) != np.asarray(bits).astype(bool)))


def occupied(w: Wave, nsym=40000, seed=1):
    """(99 % occupied bandwidth Hz, power in +-6.25 kHz at 12.5 and +-6.25 at 25 kHz offset in dBc, psd) of random data."""
    rng = np.random.default_rng(seed)
    w8 = dataclasses.replace(w, osr=max(w.os, int(np.ceil(96000 / w.rs))))
    z = modulate(bits_to_symbols(rng.integers(0, 2, nsym * (1 if w.levels == 2 else 2)), w.levels), w8)
    f, p = signal.welch(z, w8.fs, nperseg=4096, return_onesided=False, detrend=False)
    o = np.argsort(f)
    f, p = f[o], p[o] / p.sum()
    c = np.cumsum(p)
    obw = np.interp(.995, c, f) - np.interp(.005, c, f)
    acp = [10 * np.log10(p[(np.abs(f - d) < 6250)].sum() + 1e-12) for d in (12500, 25000)]
    return float(obw), acp, f, p
