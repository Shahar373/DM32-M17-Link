# SPDX-License-Identifier: MIT
"""The DM32's receive path at any internal rate: channel filter -> discriminator (with its faults) -> audio filter -> 8 kHz int16.

Phase 1's radio.dm32() works at 24 kHz. A noise click is a full turn of phase within microseconds, so a fault of the discriminator shows only at a much
higher rate; here the band-limited signal is interpolated (exact) and the discriminator runs at 24 kHz x up. SIMULATION: every fault is an assumption to try."""
from __future__ import annotations

import dataclasses

import numpy as np
from scipy import signal

from lrd import radio as R

FS, FS8 = R.FS, R.FS8


@dataclasses.dataclass(frozen=True)
class Hw:
    """What a real DM32 might be. Zero means: that fault is absent."""
    half_hz: float = 3750.
    shape: str = "fir"
    up: int = 32                                             # 32: the discriminator runs at 768 kHz
    limit_hz: float = 0.                                     # the discriminator stops there, each side
    soft_hz: float = 0.                                      # or bends: limit * tanh(f / limit)
    lag_us: float = 0.                                       # a first-order low-pass BEFORE the limit (detector bandwidth); alone it is harmless
    modulo: int = 0                                          # a digital detector at 24 kHz x this rate, differences modulo one turn
    counts: float = 5.8
    offset_hz: float = 0.                                    # a constant added by detector or converter
    hp_hz: float = 0.
    afc_hz: float = 0.                                       # corner of a loop that pulls the mean frequency
    afc_range_hz: float = 550.                               # and how far it can pull (S1: register word reads as +-550 Hz)
    noise_hz: float = 0.                                     # rms noise added after the detector, in Hz at 8 kHz
    clip: int = 32767
    drop_dc_ppm: float = 0.                                  # sample clock error, ppm


def _detect(z, hw: Hw):
    up = hw.modulo or hw.up
    u = signal.resample_poly(z, up, 1) if up > 1 else z
    d = np.empty(u.size)
    d[0] = 0
    d[1:] = np.angle(u[1:] * np.conj(u[:-1])) * (up * FS / (2 * np.pi))
    if hw.lag_us:
        a = np.exp(-1e6 / (hw.lag_us * up * FS))
        d = signal.lfilter([1 - a], [1, -a], d)
    if hw.soft_hz:
        d = hw.soft_hz * np.tanh(d / hw.soft_hz)
    if hw.limit_hz:
        d = np.clip(d, -hw.limit_hz, hw.limit_hz)
    return signal.resample_poly(d, 1, up) if up > 1 else d


def frequency(z, hw: Hw, piece=FS, margin=256):
    """Complex samples at 24 kHz, already filtered -> detector output in Hz at 24 kHz. In pieces with margins, so that any internal rate fits in memory."""
    if z.size <= 2 * piece or max(hw.up, hw.modulo) <= 4:
        return _detect(z, hw)
    out = np.empty(z.size)
    for i in range(0, z.size, piece):
        a = max(0, i - margin)
        out[i:i + piece] = _detect(z[a:i + piece + margin], hw)[i - a:][:min(piece, z.size - i)]
    return out


def afc(d, corner, reach, fs=FS):
    """A first-order loop that moves the receiver's own oscillator towards the mean frequency, at most +-reach. Its output is what is left."""
    k, n, out, w = 2 * np.pi * corner / fs, 48, np.empty_like(d), 0.
    k *= n
    for i in range(0, d.size, n):
        s = d[i:i + n] - w
        out[i:i + n] = s
        w = min(reach, max(-reach, w + k * float(s.mean())))
    return out


def receive(z, hw=Hw(), rng=None):
    """Complex baseband with noise at 24 kHz -> int16 at 8 kHz, as the firmware would copy it."""
    h = R._if(hw.half_hz, hw.shape)
    z = signal.oaconvolve(z, h, "same") if hw.shape == "fir" else signal.sosfilt(h, z)
    d = signal.oaconvolve(frequency(z, hw), R._audio(), "same") + hw.offset_hz
    if hw.afc_hz:
        d = afc(d, hw.afc_hz, hw.afc_range_hz)
    if hw.hp_hz:
        b, a = signal.butter(1, hw.hp_hz, "high", fs=FS)
        d = signal.lfilter(b, a, d)
    if hw.drop_dc_ppm:
        t = np.arange(int(d.size / (1 + abs(hw.drop_dc_ppm) * 1e-6)) - 2) * (1 + hw.drop_dc_ppm * 1e-6)
        d = np.interp(t, np.arange(d.size), d)
    x = d[:d.size // 3 * 3:3]
    if hw.noise_hz:
        x = x + (rng or np.random.default_rng(0)).normal(0, hw.noise_hz, x.size)
    return np.clip(np.round(x * hw.counts), -hw.clip - 1, hw.clip).astype(np.int16)


def noise(seconds, rng, cn0=0.):
    """White complex noise at 24 kHz; with cn0 its density fits a unit carrier at that level."""
    n = int(seconds * FS)
    sd = np.sqrt(FS / 10 ** (cn0 / 10) / 2)
    return rng.normal(0, sd, n) + 1j * rng.normal(0, sd, n)
