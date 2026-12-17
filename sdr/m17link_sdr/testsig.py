# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SYNTHETIC test transmissions: a fixed payload corpus and trial signals built through the real M17Link Core
encoder (synth.py). Nothing here transmits; it only computes samples."""
from __future__ import annotations

import dataclasses

import numpy as np

from . import synth

SMS_TEXT_MAX = 821          # one M17 packet: 823 data bytes = type 0x05 + UTF-8 + NUL

# The payload corpus. Every entry is a real SMS text the DM32 inbox can show. Keys are stable: reports refer to them.
CORPUS: dict[str, str] = {
    "en_short": "HELLO FROM PLUTO",
    "he_short": "הכול תקין",
    "he_telegram": "שלום מהטלגרם",
    "mixed": "TEST 008 בדיקה בעברית 4Z5ABC",
    "numbers": "0123456789 3.14159 -42 +972",
    "punct": "!?.,;:()[]{}\"'-_/\\@#$%^&*=+~`|<>",
    "one_char": "A",
    "he_one_char": "א",
    "frame_boundary_23": "X" * 21,                # 1+21+1 data + 2 CRC = 25 bytes: exactly one packet frame
    "frame_boundary_24": "X" * 22,                # 26 bytes: spills one byte into a second frame
    "multi_frame_he": "הודעה ארוכה בעברית שעוברת כמה מסגרות של חבילה M17, " * 3,
    "long_mixed": ("M17Link בדיקת אורך: " + "אבגדהוזחטיכלמנסעפצקרשת 0123456789 ") * 6,
    "max_ascii": "M" * SMS_TEXT_MAX,              # the largest SMS one packet holds (33 frames)
    "max_hebrew": "ש" * (SMS_TEXT_MAX // 2),      # 820 bytes of 2-byte Hebrew letters
    "emoji_utf8_4byte": "שלום 📡 M17 ✅",
}


def corpus_bytes(name: str) -> int:
    return len(CORPUS[name].encode("utf-8"))


@dataclasses.dataclass
class Trial:
    z: np.ndarray            # complex64 IQ, clean (impairments are applied by channel.apply)
    rate: float
    offset_hz: float
    starts: list[int]        # first sample of each transmission
    ends: list[int]
    texts: list[str]
    kinds: list[str]
    signal_power: float


def build(texts: list[str], *, rate: float = 250_000.0, offset_hz: float = 50_000.0, kind: str = "sms",
          src: str = "4Z5ABC", dst: str = "@ALL", lead_s: float = 0.2, gap_s: float = 0.3, tail_s: float = 0.2,
          amplitude: float = 0.3, seed: int = 0, jitter_s: float = 0.0) -> Trial:
    """Transmissions separated by silence (noise is added by the channel). ``jitter_s`` randomises the lead time."""
    rng = np.random.default_rng(seed)
    parts, starts, ends = [], [], []
    pos = 0

    def pad(s):
        nonlocal pos
        k = int(s * rate)
        parts.append(np.zeros(k, np.complex64))
        pos += k

    pad(lead_s + (rng.uniform(0, jitter_s) if jitter_s else 0.0))
    for i, t in enumerate(texts):
        bb = synth.baseband(kind, t, src, dst, msg_id=(i % 250) + 1)
        x = synth.to_iq(bb, rate, offset_hz) * np.float32(amplitude)
        starts.append(pos)
        parts.append(x)
        pos += len(x)
        ends.append(pos)
        pad(gap_s if i < len(texts) - 1 else tail_s)
    return Trial(np.concatenate(parts), rate, offset_hz, starts, ends, list(texts), [kind] * len(texts),
                 amplitude * amplitude)
