# SPDX-License-Identifier: MIT
"""Reads a Codec 2 3200 bit stream (what the gateway keeps as <id>.c2) without decoding it to audio.

Frame (64 bits, MSB first, Gray coded fields): voicing 2, Wo 7, energy 5, ten LSP differences of 5 bits.
This shows what the *transmitter* did: silence frames inside a call (an encoder underrun or a muted mic sends the
firmware's fixed silence frame, and the receiver counts it as a perfectly good frame), repeated frames (the
receiver's concealment) and octave jumps of the encoder's pitch."""
from __future__ import annotations

import numpy as np

SILENCE = bytes.fromhex("000009439ce42108")          # core/radio/radio_m17.c tx_silence
EDGE = 8                                             # 20 ms frames at each end not counted (key-up holds, flush)


def _degray(v: int) -> int:
    for s in (8, 4, 2, 1):
        v ^= v >> s
    return v


def unpack(frame: bytes) -> dict:
    n = int.from_bytes(frame[:8], "big")
    voiced = ((n >> 63) & 1, (n >> 62) & 1)
    wo = _degray((n >> 55) & 0x7F)
    e = _degray((n >> 50) & 0x1F)
    return {"voiced": voiced, "f0_hz": 50.0 + wo * 350.0 / 128, "energy_db": -10.0 + e * 50.0 / 32}


def octave_jumps(f0: np.ndarray, voiced: np.ndarray) -> tuple[int, int]:
    """(jumps, voiced pairs): consecutive voiced frames whose pitch changes by more than 1.7 times."""
    both = voiced[1:] & voiced[:-1]
    r = f0[1:] / f0[:-1]
    return int(np.sum(both & ((r > 1.7) | (r < 1 / 1.7)))), int(np.sum(both))


def analyse(bits: bytes) -> dict:
    fr = [bits[i:i + 8] for i in range(0, len(bits) // 8 * 8, 8)]
    if not fr:
        return {"frames": 0}
    p = [unpack(f) for f in fr]
    voiced = np.array([x["voiced"] == (1, 1) for x in p])
    f0 = np.array([x["f0_hz"] for x in p])
    mid = range(EDGE, len(fr) - EDGE)
    jumps, pairs = octave_jumps(f0, voiced)
    return {
        "frames": len(fr), "seconds": round(len(fr) * 0.02, 2),
        "silence_frames_mid_call": sum(1 for i in mid if fr[i] == SILENCE),
        "zero_frames": sum(1 for f in fr if f == bytes(8)),
        "repeated_frames_mid_call": sum(1 for i in mid if fr[i] == fr[i - 1] and fr[i] != SILENCE),
        "voiced_share": round(float(voiced.mean()), 3),
        "pitch_median_hz": round(float(np.median(f0[voiced])), 1) if voiced.any() else None,
        "pitch_octave_jumps": jumps, "voiced_frame_pairs": pairs,
        "energy_p95_db": round(float(np.percentile([x["energy_db"] for x in p], 95)), 1),
    }


def pitch_disagreement(fx: bytes, ref: bytes, lag: int = 1, gross: float = 0.2) -> tuple[int, int]:
    """(gross pitch errors, voiced frames) of the fixed-point encoder against the float one on the same input.
    c2fx emits each frame one later than the reference (docs/phase25-1/AUDIO_REVIEW.md section 4): lag=1."""
    a = [unpack(fx[i:i + 8]) for i in range(8 * lag, len(fx) // 8 * 8, 8)]
    b = [unpack(ref[i:i + 8]) for i in range(0, len(ref) // 8 * 8, 8)]
    err = n = 0
    for x, y in zip(a, b):
        if y["voiced"] == (1, 1):
            n += 1
            err += abs(x["f0_hz"] / y["f0_hz"] - 1) > gross
    return err, n
