# SPDX-License-Identifier: MIT
"""Bursts through the research's modulator, noise and DM32 receiver model (offline IQ arrays; no radio, no SDR). SYNTHETIC.

The frame clock is the transmitter's (no acquisition), so sync losses are not in these numbers; the research measured those."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in ("hddata", "host/sdk/python", "research/m17link-hd-voice-data"):
    if str(ROOT / p) not in sys.path:
        sys.path.insert(0, str(ROOT / p))
from hdlab import hdrx, wave  # noqa: E402
from m17link_hd import wire as W  # noqa: E402

WAVE = wave.Wave("chip", 4800, 4, 2400, "rrc", .2, osr=10)
PAD = 2000


def soft(frames, cn0, rng, doppler=0.0):
    """[AirFrame] -> [(kind, 368 LLRs)]"""
    z = np.concatenate([np.zeros(PAD), wave.modulate(W.symbols(frames), WAVE), np.zeros(PAD)])
    if doppler:
        z = z * wave.fading(z.size, 48000, doppler, rng)
    rx = hdrx.Receiver(rx="dm32")
    y = rx.soft(wave.add_noise(z, 48000, cn0, rng))
    lag = PAD + 192 * 10 + 165                              # pulse shaping and receiver filters
    r = rx.rho(y, "header")[lag - 6:lag + 7]
    lag += int(np.argmax(r)) - 6 if r.max() > .7 else 0
    out, lv = [], None
    for i, f in enumerate(frames):
        L, lv = rx._frame(y, lag + i * 1920, "header" if f.kind == W.S_HEADER else "data", lv)
        out.append((f.kind, L))
    return out


def quantise(L, bits, clip=.5):
    """What a radio would send. Each frame is scaled by its mean size; `clip` times the mean is the largest step. FM noise comes in clicks, so
    large values are not more reliable than medium ones: limiting them helps the decoder (results/soft_bits.json)."""
    L = np.asarray(L, float)
    if bits == 0:
        return L
    if bits == 1:
        return np.where(L >= 0, 1.0, -1.0)
    top = 2 ** (bits - 1) - 1
    return np.clip(np.rint(L / max(np.abs(L).mean(), 1e-9) * top / clip), -top, top)
