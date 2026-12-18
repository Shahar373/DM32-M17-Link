# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SYNTHETIC model of a receiver's filtered noise: what the IQ looks like after an SDR's analogue baseband filter.

A Pluto (AD9363) low-pass filters the receive path at the RF bandwidth (200 kHz .. 56 MHz) and the FIR/decimation
chain follows; the noise floor of the capture is therefore *not* flat across the sample rate: it is flat near the LO,
rolls off at the filter edge, and ends in a floor (ADC/digital noise) several dB lower. The channel the receiver
listens to is usually not at the LO (``lo_offset_hz``), so the passband is asymmetric around it.

This is a model for tests and studies (tests/test_noise_floor.py, noise_floor_study.py). Its parameters are chosen so
that the *original* estimator reproduces the operator's measurement (a wide 14..450 kHz reference 5.4 dB below the
channel at 200 and 400 kHz RF bandwidth, 1.8 dB at 1000 kHz; the model gives about 7 / 4.6 / 1.4 dB; sdr/docs/NOISE_FLOOR_ESTIMATOR.md). It is not a
measurement of a Pluto and must never be reported as one.
"""
from __future__ import annotations

import numpy as np


def psd(f_lo: np.ndarray, bw_hz: float, order: int = 3, stop_db: float = -6.0, tilt_db_per_100k: float = 0.0,
        rate: float | None = None) -> np.ndarray:
    """Noise power spectral density (linear, 1.0 in the passband centre) at frequencies relative to the LO."""
    fc = bw_hz / 2.0
    stop = 10 ** (stop_db / 10)
    h2 = 1.0 / (1.0 + (np.abs(f_lo) / fc) ** (2 * order))
    out = stop + (1.0 - stop) * h2
    if rate:        # the decimation filter's roll-off towards Nyquist
        out = out / (1.0 + (np.abs(f_lo) / (0.30 * rate)) ** 4)
    if tilt_db_per_100k:
        out = out * 10 ** (tilt_db_per_100k * (f_lo / 100e3) / 10)
    return out


def filtered_noise(n: int, rate: float, bw_hz: float, *, lo_offset_hz: float = 50_000.0, sigma: float = 0.01,
                   seed: int = 0, order: int = 3, stop_db: float = -6.0, tilt_db_per_100k: float = 0.0,
                   lo_spike_db: float | None = None, tones: tuple = (), adjacent: tuple = ()) -> np.ndarray:
    """Complex noise shaped by the receiver passband, in the LO-relative frame the SDR delivers.

    ``sigma``: per-component std of the unshaped noise (the passband-centre density). ``tones``: (offset from the
    channel in Hz, level in dB above the passband noise per bin... as amplitude ratio to sigma). ``adjacent``: (offset
    from the channel Hz, width Hz, dB above the local noise) band-limited noise blocks (an adjacent channel).
    ``lo_spike_db``: a DC spike at the LO frequency, in dB above the noise per bin."""
    rng = np.random.default_rng(seed)
    nfft = 1 << int(np.ceil(np.log2(max(n, 1024))))
    f = np.fft.fftfreq(nfft, 1.0 / rate)
    # the channel sits lo_offset_hz above the LO; the receiver's baseband is relative to the LO
    spec = (rng.standard_normal(nfft) + 1j * rng.standard_normal(nfft)) * sigma
    spec = spec * np.sqrt(psd(f, bw_hz, order, stop_db, tilt_db_per_100k, rate))
    for off_hz, width_hz, db in adjacent:
        fc = lo_offset_hz + off_hz
        m = np.abs(f - fc) <= width_hz / 2
        spec[m] *= 10 ** (db / 20)
    if lo_spike_db is not None:
        k = int(np.argmin(np.abs(f)))
        spec[k] += sigma * np.sqrt(nfft) * 10 ** (lo_spike_db / 20) * 0.02
    z = np.fft.ifft(spec) * np.sqrt(nfft)
    t = np.arange(nfft) / rate
    for off_hz, amp_ratio in tones:
        z = z + sigma * amp_ratio * np.exp(2j * np.pi * (lo_offset_hz + off_hz) * t)
    return z[:n].astype(np.complex64)
