# SPDX-License-Identifier: MIT
"""The four codecs, from the firmware's own sources. 8 kHz int16 in and out. No substitutes: a codec that is not built is unavailable."""
from __future__ import annotations

import ctypes as C
import functools
import hashlib

import numpy as np

from . import build

FS, UNIT = 8000, 320            # one radio frame carries 40 ms of speech in every mode
RADIO, HOST = "radio", "host"
CODECS = {
    # delay: samples by which the output follows the input, checked in tests/test_audiolab.py
    "imbe_4400": dict(kind=4400, group="mbe", name="IMBE 4400", mode="HD", bps=4400, delay=120, origin=RADIO,
                      source="RadioFoundry core/mbe (imbe_*.c)",
                      note="אותו קוד מקור שמקומפל בקושחת M17Link HD. כאן הוא רץ על המחשב."),
    "codec2_3200": dict(kind=3200, group="c2", name="Codec2 3200", mode="M17 רגיל", bps=3200, delay=320, origin=RADIO,
                        source="c2fx 1.0.0", note="אותו קוד מקור שמקומפל בקושחה לדיבור M17 רגיל. כאן הוא רץ על המחשב."),
    "codec2_1600": dict(kind=1600, group="c2", name="Codec2 1600", mode="M17 דיבור+נתונים", bps=1600, delay=480, origin=RADIO,
                        source="research/codec2/c2x1600 + c2fx", note="אותו קוד מקור שבתוסף הקושחה 0005. כאן הוא רץ על המחשב."),
    "mbe_2400": dict(kind=2400, group="mbe", name="MBE 2400", mode="טווח ארוך (מועמד)", bps=2400, delay=120, origin=HOST,
                     source="RadioFoundry core/mbe (mbe2400*.c)",
                     note="קוד המקור שייכנס לרדיו אם המצב יאושר. אף קושחת M17Link לא מריצה אותו היום."),
}


@functools.lru_cache(maxsize=None)
def _lib(group):
    lib = C.CDLL(str(build.library(group)))
    lib.lab_open.restype, lib.lab_open.argtypes = C.c_void_p, [C.c_int]
    lib.lab_encode.argtypes = [C.c_void_p, C.c_void_p, C.c_char_p]
    lib.lab_decode.argtypes = [C.c_void_p, C.c_char_p, C.c_void_p]
    lib.lab_encode.restype = lib.lab_decode.restype = lib.lab_close.restype = None
    lib.lab_close.argtypes = [C.c_void_p]
    lib.lab_samples.argtypes = lib.lab_bytes.argtypes = [C.c_int]
    return lib


class _Open:
    def __init__(self, codec):
        k = CODECS[codec]
        self.lib, self.kind = _lib(k["group"]), k["kind"]
        self.n, self.nb = self.lib.lab_samples(self.kind), self.lib.lab_bytes(self.kind)

    def __enter__(self):
        self.h = self.lib.lab_open(self.kind)
        if not self.h:
            raise RuntimeError("the codec did not open")
        return self

    def __exit__(self, *a):
        self.lib.lab_close(self.h)


def encode(codec, pcm):
    """-> the codec's frames; UNIT samples per radio frame, so pcm is padded to a multiple of it."""
    pcm = np.ascontiguousarray(np.pad(pcm, (0, -len(pcm) % UNIT)), np.int16)
    with _Open(codec) as o:
        out = []
        for i in range(0, pcm.size, o.n):
            x, b = np.ascontiguousarray(pcm[i:i + o.n]), C.create_string_buffer(o.nb)
            o.lib.lab_encode(o.h, x.ctypes.data, b)
            out.append(b.raw)
    return out


def decode(codec, frames, lost=()):
    """lost: per 40 ms radio frame. A lost frame reaches the decoder as the firmware passes it; the concealment is the codec's own."""
    with _Open(codec) as o:
        per, out = UNIT // o.n, []
        for i, b in enumerate(frames):
            y = np.zeros(o.n, np.int16)
            bad = i // per < len(lost) and lost[i // per]
            o.lib.lab_decode(o.h, None if bad else b, y.ctypes.data)
            out.append(y)
    return np.concatenate(out)


def roundtrip(codec, pcm, lost=()):
    """Through encoder and decoder, lined up with the input and of the same length."""
    d = CODECS[codec]["delay"]
    y = decode(codec, encode(codec, np.pad(pcm, (0, d + UNIT))), lost)
    return y[d:d + len(pcm)]


# ------------------------------------------------------------------------------------------------ self-test
def test_signal(n=8000):
    """A voiced and noisy test tone made with integers only, so that it is the same everywhere. Never used as speech."""
    x, s, y, y2, phase, seed = np.zeros(n, np.int16), 0, 0, 0, 0, 12345
    for i in range(n):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        period = 60 + i // 400
        phase = phase + 1 if phase < period else 0
        s = (9000 if phase == 0 else 0) if (i // 1600) % 2 == 0 else (seed >> 16) % 1200 - 600
        y, y2 = (s * 4 + y * 13 - y2 * 7) // 8, y
        x[i] = max(-30000, min(30000, y))
    return x


@functools.lru_cache(maxsize=None)
def fingerprint(codec):
    x = test_signal()
    f = encode(codec, x)
    lost = [i in (6, 7, 15) for i in range(len(x) // UNIT)]
    return hashlib.sha256(b"".join(f) + decode(codec, f, lost).astype("<i2").tobytes()).hexdigest()


def status():
    """[{id, name, ..., state: radio | host | unavailable, verified, reason}]"""
    out = []
    for c, k in CODECS.items():
        r = {"id": c, **{a: k[a] for a in ("name", "mode", "bps", "source", "note")}, "origin": k["origin"], "verified": False, "reason": "",
             "commit": build.MANIFEST["groups"][k["group"]]["commit"][:12]}
        try:
            r["verified"] = fingerprint(c) == build.MANIFEST["fingerprints"][c]
            r["state"] = k["origin"] if r["verified"] else "unavailable"
            r["reason"] = "" if r["verified"] else "הבדיקה העצמית לא התאימה לתוצאת הייחוס, ולכן הקודק חסום"
        except Exception as e:      # noqa: BLE001
            r["state"], r["reason"] = "unavailable", build_errors.get(k["group"]) or str(e)
        out.append(r)
    return out


build_errors = {}


def available():
    return [r["id"] for r in status() if r["state"] != "unavailable"]
