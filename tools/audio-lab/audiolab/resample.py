# SPDX-License-Identifier: MIT
"""Band-limited resampling (Kaiser-windowed sinc) in NumPy, for any pair of rates.

The codec works at 8 kHz. Inputs at 44.1/48 kHz are low-pass filtered at 0.9 x 4 kHz before decimation, so nothing
above 3.6 kHz aliases into the codec band. The filter is linear-phase: no added delay after compensation.
"""
from __future__ import annotations

import numpy as np

HALF_TAPS = 24          # zero crossings each side, at the lower of the two rates
ROLLOFF = 0.90
BETA = 8.6              # Kaiser beta: about 80 dB stop-band


def resample(x: np.ndarray, src: int, dst: int, block: int = 16384) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if src == dst or x.size == 0:
        return x.copy()
    if src <= 0 or dst <= 0:
        raise ValueError("sample rates must be positive")
    n_out = int(np.floor(x.size * dst / src))
    if n_out == 0:
        return np.zeros(0)
    cutoff = ROLLOFF * min(src, dst) / 2.0       # Hz
    fc = cutoff / src                             # cycles per input sample
    half = int(np.ceil(HALF_TAPS * max(1.0, src / dst)))
    out = np.empty(n_out)
    offs = np.arange(-half + 1, half + 1)
    padded = np.concatenate([np.zeros(half), x, np.zeros(half + 1)])
    for s in range(0, n_out, block):
        n = np.arange(s, min(n_out, s + block))
        t = n * (src / dst)                        # position in input samples
        base = np.floor(t).astype(np.int64)
        frac = t - base
        idx = base[:, None] + offs[None, :]        # input indices
        d = idx - t[:, None]                       # distance in input samples
        w = np.kaiser(2 * half + 1, BETA)          # sampled window, interpolated below
        u = np.clip((d + half) / (2 * half), 0.0, 1.0) * (2 * half)
        wi = np.interp(u, np.arange(2 * half + 1), w)
        h = 2 * fc * np.sinc(2 * fc * d) * wi
        out[s:s + n.size] = np.sum(padded[idx + half] * h, axis=1)
        del frac
    return out
