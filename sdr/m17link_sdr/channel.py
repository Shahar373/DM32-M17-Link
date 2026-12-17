# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SYNTHETIC RF channel impairments for complex IQ. Everything here is deterministic given its seed.

Definitions (so that a number in a report means one thing):

* ``cnr_db``: carrier-to-noise ratio, the signal's mean power |z|^2 divided by the noise power that falls inside a
  ``NOISE_REF_BW_HZ`` (12.5 kHz) bandwidth. The complex white noise is generated over the whole sample rate, so its
  per-sample variance is ``P_signal / 10^(cnr/10) * rate / 12500``. CNR is not Eb/N0 and not the SNR at the
  discriminator; it is what a spectrum analyser with a 12.5 kHz channel filter would show.
* ``cfo_hz``: carrier frequency offset added to the signal (transmitter or receiver oscillator error).
* ``sro_ppm``: sample-rate (clock) error of the receiver against the transmitter, by resampling.
* ``iq_amp_db`` / ``iq_phase_deg``: receiver IQ imbalance (Q branch gain and phase error).
* ``dc``: a complex DC term added at the receiver (LO leakage), in full-scale units.
* ``clip``: per-component clipping level in full-scale units (an overloaded ADC).
* ``multipath``: list of (delay_s, complex gain) echoes added to the direct path.
* ``fading_hz``: flat Rayleigh (``rician_k_db`` None) or Rician fading with this maximum Doppler.
* ``interferers``: other signals, each a dict ``{"kind": "tone"|"m17"|"noise_fm", "offset_hz", "rel_db",
  "start_s"}`` relative to the wanted carrier power and frequency.
* ``dropouts``: list of (start_s, dur_s) where the samples are zeroed (a lost USB buffer delivered as zeros);
  ``remove`` drops them instead (a gap the receiver never sees).
* ``truncate_s``: keep only the first N seconds (a transmission cut off).
"""
from __future__ import annotations

import dataclasses
from typing import Any

import numpy as np

NOISE_REF_BW_HZ = 12_500.0


@dataclasses.dataclass
class Impairments:
    cnr_db: float | None = None
    cfo_hz: float = 0.0
    sro_ppm: float = 0.0
    gain_db: float = 0.0
    dc: complex = 0j
    iq_amp_db: float = 0.0
    iq_phase_deg: float = 0.0
    clip: float | None = None
    multipath: list[tuple[float, complex]] = dataclasses.field(default_factory=list)
    fading_hz: float = 0.0
    rician_k_db: float | None = None
    interferers: list[dict] = dataclasses.field(default_factory=list)
    dropouts: list[tuple[float, float]] = dataclasses.field(default_factory=list)
    remove_dropouts: bool = False
    truncate_s: float | None = None
    phase_noise_deg_rms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["dc"] = [self.dc.real, self.dc.imag]
        d["multipath"] = [[t, [g.real, g.imag]] for t, g in self.multipath]
        return d


def resample_ppm(z: np.ndarray, ppm: float) -> np.ndarray:
    """The receiver's clock runs ppm fast: it takes (1 + ppm 1e-6) samples per transmitter sample."""
    if not ppm:
        return z
    n = len(z)
    m = int(n * (1 + ppm * 1e-6))
    t = np.arange(m) / (1 + ppm * 1e-6)
    t = t[t <= n - 1]
    return (np.interp(t, np.arange(n), z.real) + 1j * np.interp(t, np.arange(n), z.imag)).astype(np.complex64)


def fading_gain(n: int, rate: float, fd: float, rng: np.random.Generator, k_db: float | None = None,
                nsin: int = 16) -> np.ndarray:
    """Clarke/Jakes sum-of-sinusoids flat fading, unit mean power."""
    t = np.arange(n) / rate
    a = rng.uniform(0, 2 * np.pi, nsin)
    ph = rng.uniform(0, 2 * np.pi, (2, nsin))
    w = 2 * np.pi * fd * np.cos(a)
    g = (np.cos(np.outer(t, w) + ph[0]).sum(1) + 1j * np.cos(np.outer(t, w) + ph[1]).sum(1)) / np.sqrt(nsin)
    if k_db is None:
        return g.astype(np.complex64)
    k = 10 ** (k_db / 10)
    los = np.exp(1j * (2 * np.pi * fd * 0.7 * t + rng.uniform(0, 2 * np.pi)))
    return (np.sqrt(k / (k + 1)) * los + np.sqrt(1 / (k + 1)) * g).astype(np.complex64)


def _interferer(it: dict, n: int, rate: float, p_sig: float, rng: np.random.Generator) -> np.ndarray:
    kind = it.get("kind", "tone")
    off = float(it.get("offset_hz", 0.0))
    amp = np.sqrt(p_sig * 10 ** (float(it.get("rel_db", 0.0)) / 10))
    start = int(float(it.get("start_s", 0.0)) * rate)
    t = np.arange(n) / rate
    if kind == "tone":
        x = np.exp(2j * np.pi * off * t)
    elif kind == "noise_fm":
        # an analogue FM voice-like carrier: band-limited noise modulation, 2.5 kHz deviation
        m = np.convolve(rng.normal(0, 1, n), np.ones(64) / 8, "same")
        m = m / (np.std(m) + 1e-12) * 2500.0
        x = np.exp(1j * (2 * np.pi * off * t + 2 * np.pi * np.cumsum(m) / rate))
    elif kind == "m17":
        from . import synth
        bb = synth.baseband("sms", it.get("text", "INTERFERER 0123456789"), it.get("src", "4X9INT"))
        x = synth.to_iq(bb, rate, off)
        x = np.concatenate([x, np.zeros(max(0, n), np.complex64)])[:n]
    else:
        raise ValueError(f"unknown interferer kind {kind!r}")
    out = np.zeros(n, np.complex64)
    if start < n:
        out[start:] = (amp * x[: n - start]).astype(np.complex64)
    return out


def apply(z: np.ndarray, rate: float, imp: Impairments, seed: int = 0,
          signal_power: float | None = None) -> np.ndarray:
    """Apply the impairments to IQ ``z`` (complex64). ``signal_power`` is the wanted carrier's power used as the
    reference for CNR and interferer levels (default: mean |z|^2 over samples where the signal is present)."""
    rng = np.random.default_rng(seed)
    z = np.asarray(z, np.complex64).copy()
    if signal_power is None:
        on = np.abs(z) > 1e-6
        signal_power = float(np.mean(np.abs(z[on]) ** 2)) if on.any() else 1.0
    if imp.multipath:
        y = z.copy()
        for delay_s, g in imp.multipath:
            d = int(round(delay_s * rate))
            if 0 < d < len(z):
                y[d:] += np.complex64(g) * z[:-d]
        z = y
    if imp.fading_hz > 0:
        z = z * fading_gain(len(z), rate, imp.fading_hz, rng, imp.rician_k_db)
    z = resample_ppm(z, imp.sro_ppm)
    n = len(z)
    t = np.arange(n) / rate
    if imp.cfo_hz:
        z = z * np.exp(2j * np.pi * imp.cfo_hz * t).astype(np.complex64)
    if imp.phase_noise_deg_rms:
        pn = np.cumsum(rng.normal(0, np.deg2rad(imp.phase_noise_deg_rms) / np.sqrt(rate / 1000), n))
        z = z * np.exp(1j * pn).astype(np.complex64)
    for it in imp.interferers:
        z = z + _interferer(it, n, rate, signal_power, rng)
    if imp.gain_db:
        g = 10 ** (imp.gain_db / 20)
        z = z * np.float32(g)
        signal_power *= g * g
    if imp.cnr_db is not None:
        var = signal_power / 10 ** (imp.cnr_db / 10) * rate / NOISE_REF_BW_HZ
        s = np.sqrt(var / 2)
        z = z + (rng.normal(0, s, n) + 1j * rng.normal(0, s, n)).astype(np.complex64)
    if imp.iq_amp_db or imp.iq_phase_deg:
        a = 10 ** (imp.iq_amp_db / 20)
        p = np.deg2rad(imp.iq_phase_deg)
        i, q = z.real, z.imag
        z = (i + 1j * a * (q * np.cos(p) + i * np.sin(p))).astype(np.complex64)
    if imp.dc:
        z = z + np.complex64(imp.dc)
    if imp.clip is not None:
        c = float(imp.clip)
        z = (np.clip(z.real, -c, c) + 1j * np.clip(z.imag, -c, c)).astype(np.complex64)
    if imp.dropouts:
        keep = np.ones(n, bool)
        for s0, d in imp.dropouts:
            a0, a1 = int(s0 * rate), int((s0 + d) * rate)
            keep[max(0, a0):max(0, min(n, a1))] = False
        if imp.remove_dropouts:
            z = z[keep]
        else:
            z = np.where(keep, z, np.complex64(0))
    if imp.truncate_s is not None:
        z = z[: int(imp.truncate_s * rate)]
    return np.ascontiguousarray(z, np.complex64)


def chunks(z: np.ndarray, mode: str | int = "fixed", size: int = 16384, seed: int = 0):
    """Yield the IQ in blocks: a fixed size, or variable sizes (1 sample to 4*size) to test chunk boundaries."""
    if mode == "fixed" or isinstance(mode, int):
        s = mode if isinstance(mode, int) else size
        for i in range(0, len(z), s):
            yield z[i:i + s]
        return
    rng = np.random.default_rng(seed)
    i = 0
    while i < len(z):
        k = int(rng.choice([1, 2, 7, 63, 64, 255, size // 3, size, 4 * size]))
        yield z[i:i + k]
        i += k
