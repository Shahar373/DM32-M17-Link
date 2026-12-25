# SPDX-License-Identifier: MIT
"""Passive spectrum views of IQ blocks: power spectrum, waterfall rows, frequency offset and relative channel power.

All levels are dBFS of the converter's full scale: UNCALIBRATED. Nothing here is dBm."""
from __future__ import annotations

import numpy as np

FLOOR_DB = -200.0


def psd_dbfs(z: np.ndarray, nfft: int = 1024) -> np.ndarray | None:
    """Welch-averaged power per bin in dBFS, centred (negative frequencies first). None if the block is shorter than
    one segment (too few samples is not a quiet channel)."""
    if nfft < 16 or len(z) < nfft:
        return None
    n = len(z) // nfft
    win = np.hanning(nfft).astype(np.float32)
    x = z[: n * nfft].reshape(n, nfft) * win
    p = np.mean(np.abs(np.fft.fft(x, axis=1)) ** 2, axis=0) / (np.sum(win) ** 2)
    return np.maximum(10.0 * np.log10(np.maximum(np.fft.fftshift(p), 1e-30)), FLOOR_DB)


def reduce_bins(db: np.ndarray, width: int) -> np.ndarray:
    """At most ``width`` columns for a display: the maximum of each group, so a narrow signal stays visible."""
    if len(db) <= width:
        return db
    edges = np.linspace(0, len(db), width + 1).astype(int)
    return np.array([db[a:b].max() for a, b in zip(edges[:-1], edges[1:])])


def channel_estimate(z: np.ndarray, rate: float, offset_hz: float = 0.0, width_hz: float = 12_500.0,
                     nfft: int = 4096) -> dict | None:
    """Power in the channel at ``offset_hz`` (dBFS), the noise floor outside it (median bin, scaled to the channel
    width) and the frequency offset of the signal's power centroid from the channel centre. The offset is given only
    when the channel stands at least 6 dB above the floor: with no signal there is no offset to estimate."""
    db = psd_dbfs(z, nfft)
    if db is None:
        return None
    f = (np.arange(nfft) - nfft // 2) * rate / nfft
    p = 10 ** (db / 10)
    inside = np.abs(f - offset_hz) <= width_hz / 2
    if not inside.any() or inside.all():
        return None
    total = float(p[inside].sum()) / 1.5                       # Hann equivalent noise bandwidth
    floor = float(np.median(p[~inside])) * int(inside.sum()) / 1.5 / np.log(2)
    chan_db = 10 * np.log10(max(total, 1e-30))
    above = chan_db - 10 * np.log10(max(floor, 1e-30))
    offset = None
    if above >= 6.0:
        excess = np.maximum(p[inside] - float(np.median(p[~inside])), 0.0)
        if excess.sum() > 0:
            offset = float((excess * (f[inside] - offset_hz)).sum() / excess.sum())
    return {"level_dbfs": float(chan_db), "above_floor_db": float(above), "offset_hz": offset}
