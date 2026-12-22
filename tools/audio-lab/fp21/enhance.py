# SPDX-License-Identifier: MIT
"""Enhancement candidates, 8 kHz float [-1, 1]. Phase 22A's stages (audiolab.processing) are reused; new here are two
EQ curves and RNNoise. Each candidate states its algorithmic latency. None of them can restore what a vocoder threw
away: they change level, tone and noise only."""
from __future__ import annotations

import functools
import importlib.util
from pathlib import Path

import numpy as np

from audiolab import processing as P
from audiolab.resample import resample

FS = 8000


def _peq(x, f0, gain_db, q=1.0):
    a_ = 10 ** (gain_db / 40)
    w = 2 * np.pi * f0 / FS
    al, c = np.sin(w) / (2 * q), np.cos(w)
    return P._biquad(x, (1 + al * a_, -2 * c, 1 - al * a_), (1 + al / a_, -2 * c, 1 - al / a_))


def _shelf(x, f0, gain_db, high):
    a_ = 10 ** (gain_db / 40)
    w = 2 * np.pi * f0 / FS
    al, c = np.sin(w) / 2 * np.sqrt(2), np.cos(w)
    s = -1 if high else 1
    k = 2 * np.sqrt(a_) * al
    b = (a_ * ((a_ + 1) - s * (a_ - 1) * c + k), s * 2 * a_ * ((a_ - 1) - s * (a_ + 1) * c),
         a_ * ((a_ + 1) - s * (a_ - 1) * c - k))
    a = ((a_ + 1) + s * (a_ - 1) * c + k, -s * 2 * ((a_ - 1) + s * (a_ + 1) * c), (a_ + 1) + s * (a_ - 1) * c - k)
    return P._biquad(x, b, a)


def eq_warm(x):
    """Softer, less 'tinny': +2 dB below 400 Hz, -4 dB above 2.8 kHz."""
    return _shelf(_shelf(x, 400, 2.0, False), 2800, -4.0, True)


def eq_presence(x):
    """Clarity: -3 dB below 300 Hz, +3 dB around 2.2 kHz."""
    return _peq(_shelf(x, 300, -3.0, False), 2200, 3.0, 0.9)


def agc_limit(x):
    """Gated AGC (holds its gain below -50 dBFS) into a soft limiter."""
    return P.soft_limit(P.agc(x))


def normalize_limit(x):
    """Whole-recording normalisation (stored messages only) with a peak ceiling."""
    return P.peak_limit(P.normalize(x))


def limiter(x):
    return P.peak_limit(x, ceiling_dbfs=-3.0)


def denoise(x):
    """Conservative spectral subtraction (at most 10 dB)."""
    return P.noise_reduce(x)


@functools.cache
def _rnnoise_module():
    """pyrnnoise's ctypes binding and bundled library, loaded as a single file: its package __init__ imports a PyPI
    package that is also called 'audiolab' and would collide with the lab's own. None when not installed."""
    spec = importlib.util.find_spec("pyrnnoise")
    if spec is None or not spec.submodule_search_locations:
        return None
    path = Path(next(iter(spec.submodule_search_locations))) / "rnnoise.py"
    if not path.exists():
        return None
    s = importlib.util.spec_from_file_location("fp21_rnnoise_binding", path)
    m = importlib.util.module_from_spec(s)
    try:
        s.loader.exec_module(m)
    except OSError:
        return None
    return m


def rnnoise(x):
    """RNNoise (BSD-3, a small recurrent network, 48 kHz, 10 ms frames). Raspberry Pi only."""
    m = _rnnoise_module()
    hi = (np.clip(resample(x, FS, 48000), -1, 1) * 32767).astype(np.int16)
    st = m.create()
    try:
        out = [m.process_mono_frame(st, hi[i:i + m.FRAME_SIZE])[0] for i in range(0, hi.size, m.FRAME_SIZE)]
    finally:
        m.destroy(st)
    y = resample(np.concatenate(out).astype(np.float64) / 32768, 48000, FS)
    return np.pad(y, (0, max(0, x.size - y.size)))[: x.size]


def rnnoise_available() -> bool:
    return _rnnoise_module() is not None


# id -> (function, algorithmic latency in ms (None: needs the whole recording), runs causally on the DM32?)
CANDIDATES = {
    "eq_warm": (eq_warm, 0.0), "eq_presence": (eq_presence, 0.0), "agc": (agc_limit, 0.0),
    "normalize": (normalize_limit, None), "limiter": (limiter, 2.0), "denoise": (denoise, 32.0),
    "rnnoise": (rnnoise, 20.0),
}


def candidates() -> dict:
    return {k: v for k, v in CANDIDATES.items() if k != "rnnoise" or rnnoise_available()}
