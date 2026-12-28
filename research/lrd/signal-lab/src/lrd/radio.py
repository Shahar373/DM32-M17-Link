# SPDX-License-Identifier: MIT
"""Waveforms, channels and the three receiver front ends. Every front end returns complex samples at 8 kHz, so one detector serves all.

  IQ     model A / C: complex baseband with white noise (an SDR after decimation; ideal when the detector is given time and frequency)
  DM32   model B: channel filter -> limiter + discriminator -> measured audio response -> 8 kHz, 16 bit with clipping. Then either
           "remod"  integrate the frequency samples to a phase and form exp(j phase): a hard-limited copy of the IF, narrow-band filters work on it
           "linear" the frequency samples themselves (a real signal), as FP3.1's modem uses them

DM32 numbers: LRD-S1 hardware contract 1.0 (configs/dm32.json has the revision and commit)."""
from __future__ import annotations

import dataclasses
import functools
import json
from pathlib import Path

import numpy as np
from scipy import signal

from . import units

FS, FS8, SYM = 24000, 8000, 4800                       # 24 kHz: results/rate_check.csv shows 24 to 192 kHz agree
DEC = FS // FS8
CFG = json.loads((Path(__file__).resolve().parents[2] / "configs" / "dm32.json").read_text())
AUDIO_HZ, AUDIO_DB = CFG["audio_hz"], CFG["audio_db"]


# ---------------------------------------------------------------- sending
@functools.cache
def rrc(a, os, span=8):
    t = np.arange(-span * os, span * os + 1) / os
    with np.errstate(divide="ignore", invalid="ignore"):
        h = (np.sin(np.pi * t * (1 - a)) + 4 * a * t * np.cos(np.pi * t * (1 + a))) / (np.pi * t * (1 - (4 * a * t) ** 2))
    h[np.isclose(t, 0)] = 1 - a + 4 * a / np.pi
    h[np.isclose(np.abs(t), 1 / (4 * a))] = a / np.sqrt(2) * ((1 + 2 / np.pi) * np.sin(np.pi / 4 / a) + (1 - 2 / np.pi) * np.cos(np.pi / 4 / a))
    return h / h.sum() * os


def chip_tx(levels, dev, fs=FS):
    """The DM32's transmitter: dibits as levels (+-1, +-3) at 4800/s, outer deviation dev -> constant envelope at fs. First symbol starts at sample 0."""
    os = fs // SYM
    x = np.zeros(levels.size * os)
    x[os // 2::os] = levels
    f = signal.oaconvolve(x, rrc(.2, os), "same") * dev / 3
    return np.exp(2j * np.pi * np.cumsum(f) / fs)


def dither(freq_hz, dev):
    """Dibit levels whose running phase follows a wanted frequency per 1/4800 s (|f| <= dev): error feedback on phase, as more than four tones or a
    chirp would be made. NOT in the contract: needs hardware validation."""
    want, out, e = np.asarray(freq_hz, float) * 3 / dev, np.empty(len(freq_hz)), 0.
    L = np.array([-3., -1., 1., 3.])
    for i, w in enumerate(want.tolist()):
        v = L[min(3, max(0, int(round((w + e + 3) / 2))))]
        e += w - v
        out[i] = v
    return out


def ideal_tx(freq_hz, sym_s, fs=FS):
    """Continuous-phase FSK with ideal rectangular frequency steps; freq_hz per symbol of sym_s seconds."""
    n = int(round(len(freq_hz) * sym_s * fs))
    f = np.asarray(freq_hz, float)[np.minimum((np.arange(n) / fs / sym_s + 1e-9).astype(int), len(freq_hz) - 1)]
    return np.exp(2j * np.pi * np.cumsum(f) / fs)


# ---------------------------------------------------------------- channel
def fading(n, fs, doppler, rng, k_db=None, los_hz=0.):
    """Flat Rayleigh or Rician gain with Clarke's spectrum, mean power one: 32 random directions. los_hz: Doppler of the direct path."""
    m = max(2, int(n / fs * max(100., doppler * 16)) + 2)
    t = np.linspace(0, n / fs, m)
    th, ph = rng.uniform(0, 2 * np.pi, (2, 32))
    g = np.exp(1j * (2 * np.pi * doppler * np.cos(th)[:, None] * t + ph[:, None])).sum(0) / np.sqrt(32)
    if k_db is not None:
        k = units.lin(k_db)
        g = np.sqrt(k / (k + 1)) * np.exp(2j * np.pi * los_hz * t) + g / np.sqrt(k + 1)
    x = np.arange(n) / n * (m - 1)
    return np.interp(x, np.arange(m), g.real) + 1j * np.interp(x, np.arange(m), g.imag)


@dataclasses.dataclass
class Channel:
    """cfo Hz, drift Hz/s, clock error ppm of the sender; Rayleigh when doppler is set, Rician with k_db; two rays with delay_s of equal mean power;
    impulses: (per second, seconds long, dB over the noise); tone / fm: (offset Hz, dB re the wanted carrier) interferers."""
    cn0: float
    cfo: float = 0.
    drift: float = 0.
    ppm: float = 0.
    doppler: float = 0.
    k_db: float | None = None
    delay_s: float = 0.
    impulses: tuple | None = None
    tone: tuple | None = None
    fm: tuple | None = None

    def apply(self, z, rng, lead, tail, fs=FS):
        """-> received complex baseband: lead s of noise, the signal, tail s of noise."""
        if self.ppm:
            n = int(z.size / (1 + self.ppm * 1e-6))
            t = np.arange(n) * (1 + self.ppm * 1e-6)
            z = np.interp(t, np.arange(z.size), z.real) + 1j * np.interp(t, np.arange(z.size), z.imag)
        if self.doppler:
            if self.delay_s:
                d = int(round(self.delay_s * fs))
                z = (z * fading(z.size, fs, self.doppler, rng) + np.roll(z, d) * fading(z.size, fs, self.doppler, rng)) / np.sqrt(2)
            else:
                z = z * fading(z.size, fs, self.doppler, rng, self.k_db)
        z = np.concatenate([np.zeros(int(lead * fs)), z, np.zeros(int(tail * fs))]).astype(np.complex128)
        t = np.arange(z.size) / fs
        if self.cfo or self.drift:
            z = z * np.exp(2j * np.pi * (self.cfo * t + self.drift * t * t / 2))
        if self.tone:
            z = z + 10 ** (self.tone[1] / 20) * np.exp(2j * np.pi * (self.tone[0] * t + rng.uniform()))
        if self.fm:                                                                # an ordinary 4FSK transmission next door or on top
            o = chip_tx(rng.choice([-3., -1., 1., 3.], z.size * SYM // fs + 2), 2400., fs)[:z.size]
            z = z + 10 ** (self.fm[1] / 20) * o * np.exp(2j * np.pi * self.fm[0] * t)
        sd = units.noise_sd(self.cn0, fs)
        w = rng.normal(0, sd, z.size) + 1j * rng.normal(0, sd, z.size)
        if self.impulses:
            rate, sec, up = self.impulses
            for a in rng.uniform(0, z.size, rng.poisson(rate * z.size / fs)).astype(int):
                w[a:a + max(1, int(sec * fs))] *= 10 ** (up / 20)
        return z + w


# ---------------------------------------------------------------- receiving
@dataclasses.dataclass(frozen=True)
class Dm32:
    """half_hz: channel filter, each side. shape: "fir" steep, "butter" a soft 4th-order one. counts: audio scale (5.7 to 6.0 is what the radio has;
    less stands for a lower audio gain setting). hp: a high-pass the contract does not see down to 6 Hz (0 = none). gain_err: what the receiver
    believes wrongly about the scale. bits: sample width."""
    half_hz: float = CFG["half_hz"]
    shape: str = "fir"
    counts: float = CFG["counts_per_hz"]
    hp: float = 0.
    clip: int = 32767
    gain_err: float = 0.
    limit_hz: float = 0.            # the discriminator's own range, each side: clicks are cut there before the audio filter (0 = none)
    afc_hz: float = 0.              # corner of a first-order loop that pulls the mean frequency to the centre (0 = off)


@functools.cache
def _if(half, shape):
    if shape == "fir":
        return signal.firwin(int(6 * FS / half) | 1, half, fs=FS, window=("kaiser", 6))
    return signal.butter(4, half, fs=FS, output="sos")


@functools.cache
def _audio():
    f = np.r_[AUDIO_HZ, FS / 2]
    return signal.firwin2(1201, f, 10 ** (np.r_[AUDIO_DB, -80] / 20), fs=FS)


def disc(z):
    """Instantaneous frequency, Hz."""
    d = np.zeros(z.size)
    d[1:] = np.angle(z[1:] * np.conj(z[:-1])) * FS / (2 * np.pi)
    return d


def dm32(z, rx=Dm32(), phase=0.):
    """Complex baseband at FS -> what the firmware reads: int16 at 8 kHz."""
    h = _if(rx.half_hz, rx.shape)
    z = signal.oaconvolve(z, h, "same") if rx.shape == "fir" else signal.sosfilt(h, z)
    if rx.limit_hz:                                                               # a click is much shorter than 1/FS: cut it at 192 kHz
        u = signal.resample_poly(z, 8, 1)
        d = np.r_[0., np.angle(u[1:] * np.conj(u[:-1])) * 8 * FS / (2 * np.pi)]
        d = signal.resample_poly(np.clip(d, -rx.limit_hz, rx.limit_hz), 1, 8)
    else:
        d = disc(z)
    d = signal.oaconvolve(d, _audio(), "same")
    if rx.afc_hz:                                                                 # first-order pulling = a high-pass on the mean frequency
        b, a = signal.butter(1, rx.afc_hz, "high", fs=FS)
        d = signal.lfilter(b, a, d)
    if rx.hp:
        b, a = signal.butter(1, rx.hp, "high", fs=FS)
        d = signal.lfilter(b, a, d)
    x = np.interp((np.arange(d.size // DEC - 2) + phase) * DEC, np.arange(d.size), d) if phase else d[:d.size // DEC * DEC:DEC]
    return np.clip(np.round(x * rx.counts), -rx.clip - 1, rx.clip).astype(np.int16)


@functools.cache
def equaliser(top=3300., taps=257):
    """8 kHz filter that undoes the audio response up to top and has gain exactly one at zero frequency."""
    f = np.linspace(0, 4000, 801)
    g = 10 ** (-np.interp(f, AUDIO_HZ, AUDIO_DB) / 20)
    g[f > top] = 0
    h = signal.firwin2(taps, f, g, fs=FS8)
    return h / h.sum() * 10 ** (-AUDIO_DB[0] / 20)


def remod(x, rx=Dm32(), scale=1., undo_hp=0.):
    """Frequency samples -> phase -> hard-limited complex signal at 8 kHz. undo_hp: corner of a first-order high-pass to invert."""
    f = np.asarray(x, float) / rx.counts * (1 + rx.gain_err) * scale
    if undo_hp:
        b, a = signal.butter(1, undo_hp, "high", fs=FS8)
        f = signal.lfilter(a, b, f)
    return np.exp(2j * np.pi * np.cumsum(np.convolve(f, equaliser(), "same")) / FS8)


def linear(x, rx=Dm32()):
    """Frequency samples in Hz."""
    return np.convolve(np.asarray(x, float) / rx.counts * (1 + rx.gain_err), equaliser(), "same")


def front(z, model, rng=None, rx=Dm32()):
    """The one entry: "iq" (alias-free decimation), "remod" or "linear"."""
    if model == "iq":
        return signal.resample_poly(z, 1, DEC)
    x = dm32(z, rx, rng.uniform() if rng is not None else 0.)
    return remod(x, rx) if model == "remod" else linear(x, rx)


def occupied(z, fs=FS, share=.99):
    f, p = signal.welch(z, fs, nperseg=8192, return_onesided=False, detrend=False)
    o = np.argsort(f)
    c = np.cumsum(p[o]) / p.sum()
    return float(np.interp(1 - (1 - share) / 2, c, f[o]) - np.interp((1 - share) / 2, c, f[o]))
