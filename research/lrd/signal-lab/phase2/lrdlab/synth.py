# SPDX-License-Identifier: MIT
"""Deterministic made-up recordings with a known truth, in the real formats. SYNTHETIC: they test the laboratory, they say nothing about a radio."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from lrd import exchange as E, modem as X, radio as R

from . import capture as C, iq as I, path as P

COUNTS = 1 / C.NOMINAL["hz_per_count"]
OFF = dict(state="off", register="0x73=0x6681", pull_range_hz=0)
SCENES = {                                                   # name: (what it is, seconds, signal, hardware faults, metadata)
    "01-noise-clean": ("noise only, nothing wrong", 60, None, {}, {}),
    "02-noise-capacitor": ("noise only, a capacitor with a 0.3 Hz corner in the way", 60, None, dict(hp_hz=.3), {}),
    "03-carrier-clean": ("steady carrier at 30 dB-Hz, nothing wrong", 20, dict(cn0=30, hz=300.), {}, dict(afc_state=OFF)),
    "04-carrier-short": ("the same in 5 s, the longest gapless capture at 115200 baud", 5, dict(cn0=30, hz=300.), {}, dict(afc_state=OFF)),
    "05-carrier-stops": ("the discriminator stops at 100 kHz: clicks lose area", 20, dict(cn0=30, hz=300.), dict(limit_hz=1e5, up=64), {}),
    "06-carrier-gain": ("counts per Hz 6 % higher than nominal", 20, dict(cn0=30, hz=300.), dict(gain=1.06), {}),
    "07-carrier-afc": ("AFC pulls the carrier to the center, corner 0.3 Hz", 20, dict(cn0=30, hz=300.), dict(afc_hz=.3), {}),
    "08-clipping": ("receive gain four times too high: samples at the 16-bit limits", 10, None, dict(gain=4.), {}),
    "09-gaps": ("two gaps of known and one of unknown length", 20, dict(cn0=30, hz=300.), {}, {}),
    "10-damaged": ("a file that is not the one described", 5, None, {}, {}),
    "11-pair": ("an LRD-M text burst, heard by the DM32 and by an SDR with its own clock, tuning, start and gain", 32, dict(cn0=36, burst=True), {}, {}),
    "12-pair-weak": ("the same burst at 24 dB-Hz: it decodes, but the pair can no longer be matched", 32, dict(cn0=24, burst=True), {}, {})}


def rng(name):
    return np.random.default_rng([ord(c) for c in name])


def burst(seconds, r, ms=30, k=448, hz=140., drift=.4):
    """One LRD-M burst of test pair 1 -> unit signal at 24 kHz, the information bits"""
    m = E.radio_plans(ms)[k].mode
    info = r.integers(0, 2, k - 24).astype(np.uint8)
    z = X.send(X.tones_of(m, X.seal(info, 1), X.tag_of(1, 5)), m)
    s = np.zeros(int(seconds * R.FS), complex)
    a = int(2.5 * R.FS)
    n = min(z.size, s.size - a)
    t = np.arange(n) / R.FS
    s[a:a + n] = z[:n] * np.exp(2j * np.pi * (hz * t + drift * t ** 2 / 2))
    return s, info


def dm32(name, folder=None):
    """-> (int16 samples, the noiseless signal at 24 kHz or None); with a folder the capture is written there"""
    what, sec, sig, bad, meta = SCENES[name]
    r, bad = rng(name), dict(bad)
    gain, lead = bad.pop("gain", 1.), .5
    z, s = P.noise(sec + 2 * lead, r, (sig or {}).get("cn0", 30)), None
    if sig:
        s = burst(sec + 2 * lead, r)[0] if sig.get("burst") else np.exp(2j * np.pi * sig["hz"] * np.arange(z.size) / R.FS)
        z = z + s
    x = P.receive(z, P.Hw(**{"up": 16, "counts": COUNTS * gain, **bad}), r)[int(lead * 8000):][:int(sec * 8000)]
    gaps = []
    if name == "09-gaps":
        keep = np.ones(x.size, bool)
        for a, n, why in ((40000, 256, "overrun"), (90000, 512, "overrun"), (130000, None, "source_restart")):
            keep[a:a + (n or 700)] = False
            gaps.append((int(keep[:a].sum()), n, why))
        x = x[keep]
    if folder:
        d = C.write(Path(folder) / name, x, name, gaps, gain_calibration=C.NOMINAL, center_frequency_hz=433500000, extensions=dict(scene=what, truth=dict(signal={k: v for k, v in (sig or {}).items()}, faults={**bad, "gain": gain})), **meta)
        if name == "10-damaged":
            b = bytearray((d / "capture.raw").read_bytes())
            b[1000] ^= 4
            (d / "capture.raw").write_bytes(b)
    return x, s


def sdr(name, path=None, rate=48000, ppm=11., hz=-3.7, late=1.3, more=8., cn0=None, seed=5, offset=9000.):
    """The same signal at an SDR of its own: other noise, clock (ppm), oscillator (hz), start (late: seconds before the DM32's first sample), level (more: dB better).
    offset: where in the recording the channel lies. -> complex samples at `rate`; with a path a 16-bit WAV with center frequency"""
    from scipy import signal
    sec = SCENES[name][1]
    s = dm32(name)[1] if SCENES[name][2] else None
    r = np.random.default_rng([seed, *map(ord, name)])
    n = int((sec + late + 1) * rate)
    t = np.arange(n) / rate * (1 + ppm * 1e-6) - late + .5                     # time in the signal
    z = np.zeros(n, complex)
    if s is not None:
        up = signal.resample_poly(np.pad(s, 64), 8, 1)                         # 192 kHz: straight lines between samples are then good enough
        p = (t + 64 / R.FS) * 8 * R.FS
        z = np.interp(p, np.arange(up.size), up.real, 0, 0) + 1j * np.interp(p, np.arange(up.size), up.imag, 0, 0)
    z *= np.exp(2j * np.pi * (offset + hz) * np.arange(n) / rate)
    c = (SCENES[name][2] or {}).get("cn0", 30) + more if cn0 is None else cn0
    sd = np.sqrt(rate / 10 ** (c / 10) / 2)
    z = z + r.normal(0, sd, n) + 1j * r.normal(0, sd, n)
    z *= .12 / np.sqrt(np.mean(np.abs(z) ** 2))
    if path:
        I.write_wav(path, z, rate, 433500000 - offset, gain=1.)
        Path(str(path) + ".truth.json").write_text(json.dumps(dict(ppm=ppm, hz=hz, late=late, offset_hz=offset, label="SYNTHETIC"), indent=1) + "\n", "utf-8")
    return z


def make(folder, names=None):
    """All scenes -> folder; the paired ones with their SDR recording beside them."""
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    for n in names or SCENES:
        dm32(n, d)
        if "pair" in n:
            sdr(n, d / f"{n}-sdr.wav")
    return d
