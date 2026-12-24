# SPDX-License-Identifier: MIT
"""Real speech in the candidate frames (HOST). Needs the codecs of tools/audio-lab/fp21/build.sh in the tree that $ALINK_HD points into.
All codecs get the same treatment of lost frames: repeat for 80 ms, then silence."""
from __future__ import annotations

import ctypes as C
import functools
import json
import wave

import numpy as np

from . import ROOT

CODEC = {"std": "codec2_3200", "hd": "imbe_4400", "c32k7": "codec2_3200", "mbe24r3": "mbe_2400", "mbe24x2": "mbe_2400", "c16r4": "codec2_1600", "c16x2": "codec2_1600"}
FS, HOLD_MS = 8000, 80


@functools.cache
def clips():
    """(name, language, pcm): the eight uncoded clips the two listening pages already hold (FLEURS, CC BY 4.0; see their ATTRIBUTION.md)."""
    out = []
    for d in ("fp21-audio-quality", "m17link-hd-voice-data"):
        p = ROOT / "research" / d / "listening"
        for it in json.loads((p / "key.json").read_text(encoding="utf-8"))["items"]:
            for c in it["clips"]:
                if c["variant"] in ("source", "no codec"):
                    with wave.open(str(p / c["file"])) as w:
                        assert w.getframerate() == FS and w.getnchannels() == 1
                        out.append((it["id"], it["id"][:2], np.frombuffer(w.readframes(w.getnframes()), "<i2")))
    return out


def _lib():
    from hdlab import codecs
    return codecs


WIDTH = (7, 4, 6, 9, 7, 4, 4, 4, 3)            # MBE 2400's parameter fields: 48 bits, without the FEC of its own 72-bit frame


def mbe_strip(b9):
    """One 9-byte frame -> its 48 parameter bits as 6 bytes."""
    b = (C.c_uint16 * 9)()
    _lib().V._mbe_lib().mbe2400_frame_unpack(bytes(b9), b)
    v = 0
    for i, w in enumerate(WIDTH):
        v = v << w | (b[i] >> 1 if i == 8 else b[i])
    return v.to_bytes(6, "big")


def mbe_fill(b6):
    v, b = int.from_bytes(bytes(b6), "big"), (C.c_uint16 * 9)()
    for i in reversed(range(9)):
        b[i] = (v & (1 << WIDTH[i]) - 1) << (i == 8)
        v >>= WIDTH[i]
    out = C.create_string_buffer(9)
    _lib().V._mbe_lib().mbe2400_frame_pack(b, out)
    return out.raw


def encode(codec, pcm):
    """-> (n, bytes) frames of 40 ms."""
    X = _lib()
    pcm = pcm[:pcm.size // 320 * 320]
    if codec == "codec2_1600":
        return np.frombuffer(X.V.c2_encode(pcm, 1600, "fx"), np.uint8).reshape(-1, 8)
    e = {"codec2_3200": lambda: X.Codec2("fx"), "imbe_4400": lambda: X.Mbe(4400), "mbe_2400": lambda: X.Mbe(2400)}[codec]()
    f = [np.frombuffer(mbe_strip(b) if codec == "mbe_2400" else b, np.uint8) for b in e.encode(pcm)]
    return np.stack([np.concatenate(f[i:i + 2]) for i in range(0, len(f), 2)])


def decode(codec, frames, lost):
    """frames (n, bytes); lost: per 40 ms frame. -> pcm"""
    X = _lib()
    f, last = [], None
    for x, bad in zip(frames, lost):
        last = x if not bad or last is None else last
        f.append(last)
    f = np.stack(f)
    if codec == "codec2_1600":
        y = X.V.c2_decode(f.tobytes(), 1600, "ref")
    elif codec == "codec2_3200":
        y = X.V.c2_decode(f.tobytes(), 3200, "ref")
    else:
        fr = [b.tobytes() for b in f.reshape(2 * len(f), -1)]
        y = X.Mbe(4400).decode(fr) if codec == "imbe_4400" else X.Mbe(2400).decode([mbe_fill(b) for b in fr])
    g, run = np.ones(len(f)), 0
    for i, bad in enumerate(lost):
        run = run + 1 if bad else 0
        g[i] = run * 40 <= HOLD_MS
    if lost[0]:
        g[:int(np.argmin(lost)) if not all(lost) else len(lost)] = 0
    return (y[:320 * len(f)] * np.repeat(g, 320)[:y.size]).astype(np.int16)


@functools.cache
def lag(codec):
    """Samples by which the codec's output follows its input, by the best STOI on the first clip."""
    from pystoi import stoi
    x = clips()[0][2]
    fr = encode(codec, x)
    y = decode(codec, fr, np.zeros(len(fr), bool))
    n = y.size - 640
    return max(range(0, 640, 20), key=lambda d: stoi(x[:n], y[d:d + n], FS))


def score(codec, x, y):
    from pystoi import stoi
    d = lag(codec)
    n = min(x.size, y.size - d)
    return stoi(x[:n], y[d:d + n], FS)
