# SPDX-License-Identifier: MIT
"""Real M17 packet bursts at symbol level, and a parameterised transmitter model (for model-mismatch studies).

``burst()`` takes the symbols from the C core's own encoder (m17_tx_packet_symbols), so the preamble, the sync words,
the interleaving, the scrambling and the FEC are the real ones. ``tx_baseband()`` is the Python re-implementation of
the core's FM modulator; with the nominal parameters it equals ``m17_modulate_baseband`` (checked in the tests:
correlation 0.99999999). Its parameters (deviation scale, RRC alpha, an audio-path low-pass) are the knobs of the
transmitter-mismatch study.
"""
from __future__ import annotations

import ctypes as C
import dataclasses
import math

import numpy as np

FS = 48_000.0
SPS = 10
FRAME_SYMBOLS = 192
SYNC_SYMBOLS = 8
DEV = 800.0
LEVELS = np.array([-3, -1, 1, 3])
GRAY = {3: (0, 1), 1: (0, 0), -1: (1, 0), -3: (1, 1)}      # symbol -> (MSB, LSB)
SYNC_LSF = 0x55F7


def rrc_taps(sps: int = SPS, span: int = 8, a: float = 0.5) -> np.ndarray:
    """Root-raised-cosine, energy-normalised (sum h^2 = sps), as the core's m17_rrc_taps."""
    n = span * sps + 1
    t = (np.arange(n) - (n - 1) // 2) / sps
    h = np.empty(n)
    for i, ti in enumerate(t):
        if abs(ti) < 1e-9:
            h[i] = 1.0 - a + 4.0 * a / math.pi
        elif abs(abs(ti) - 1.0 / (4.0 * a)) < 1e-9:
            h[i] = a / math.sqrt(2) * ((1 + 2 / math.pi) * math.sin(math.pi / (4 * a))
                                       + (1 - 2 / math.pi) * math.cos(math.pi / (4 * a)))
        else:
            h[i] = (math.sin(math.pi * ti * (1 - a)) + 4 * a * ti * math.cos(math.pi * ti * (1 + a))) / (
                math.pi * ti * (1 - (4 * a * ti) ** 2))
    return h * math.sqrt(sps / np.sum(h * h))


NOMINAL = rrc_taps()


@dataclasses.dataclass(frozen=True)
class TxModel:
    """The transmitter. The nominal M17 modulator is TxModel(); anything else is a *mismatch* the receiver does not
    know about."""
    dev_scale: float = 1.0          # deviation error: 1.05 = +5 %
    alpha: float = 0.5              # RRC roll-off of the frequency pulse
    lpf_hz: float = 0.0             # extra one-pole low-pass on the frequency waveform (audio path), 0 = none
    span: int = 8


def sync_symbols(word: int = SYNC_LSF) -> np.ndarray:
    bits = [(word >> (15 - i)) & 1 for i in range(16)]
    inv = {v: k for k, v in GRAY.items()}
    return np.array([inv[(bits[2 * i], bits[2 * i + 1])] for i in range(8)])


def preamble_symbols() -> np.ndarray:
    return np.array([3 if i % 2 == 0 else -3 for i in range(FRAME_SYMBOLS)])


def known_head() -> np.ndarray:
    """The 200 symbols every packet burst starts with: preamble (192) + the LSF sync word (8)."""
    return np.concatenate([preamble_symbols(), sync_symbols()])


def tx_baseband(sym: np.ndarray, tx: TxModel = TxModel(), tail: int = 8) -> tuple[np.ndarray, int]:
    """Unit-amplitude complex baseband at 48 kS/s; returns (z, centre sample of symbol 0 = 4 symbols in)."""
    n = (len(sym) + tail) * SPS
    c0 = 4 * SPS
    up = np.zeros(n)
    up[c0 + np.arange(len(sym)) * SPS] = sym
    taps = NOMINAL if (tx.alpha == 0.5 and tx.span == 8) else rrc_taps(span=tx.span, a=tx.alpha)
    half = (len(taps) - 1) // 2
    f = np.convolve(up, taps)[half:half + n] * DEV * tx.dev_scale
    if tx.lpf_hz > 0:
        a = math.exp(-2 * math.pi * tx.lpf_hz / FS)
        f = _onepole(f, a)
    ph = 2 * np.pi * np.cumsum(f) / FS
    return np.exp(1j * ph), c0


def _onepole(x: np.ndarray, a: float) -> np.ndarray:
    # y[n] = (1-a) x[n] + a y[n-1]; done with an FFT-free recursive filter in blocks (numpy has no lfilter)
    y = np.empty_like(x)
    acc = 0.0
    b = 1.0 - a
    for i, v in enumerate(x):          # lengths are a few thousand samples: a Python loop is fine for research
        acc = b * v + a * acc
        y[i] = acc
    return y


@dataclasses.dataclass
class Burst:
    text: str
    sym: np.ndarray            # all symbols of the burst (preamble ... EOT), int
    nframes: int               # frames after the preamble: LSF + packet frames + EOT
    lsf: bytes
    payload: bytes


def burst(text: str, src: str = "4Z5ABC", dst: str = "@ALL") -> Burst:
    """A real SMS packet burst: the core's symbols for the DM32's message format (packet type 0x05)."""
    from m17link import core
    from m17link_sdr import synth
    lsf = synth.lsf(src, dst)
    pl = synth.sms_payload(text)
    n = ((len(pl) + 2 + 24) // 25 + 3) * FRAME_SYMBOLS
    syms = (C.c_int8 * n)()
    k = core.lib.m17_tx_packet_symbols(core.buf(lsf), core.buf(pl), len(pl), syms, n)
    s = np.array(syms[:k], int)
    return Burst(text, s, k // FRAME_SYMBOLS - 1, lsf, pl)


def symbols_to_onair_bits(sym: np.ndarray) -> np.ndarray:
    out = np.empty(2 * len(sym), int)
    for i, s in enumerate(sym):
        out[2 * i], out[2 * i + 1] = GRAY[int(s)]
    return out
