# SPDX-License-Identifier: MIT
"""ctypes over liblr.so: the portable C of the long-range frame and the controller."""
import ctypes as C
import functools
import os
from pathlib import Path

import numpy as np

from . import HERE


class Lk(C.Structure):
    _fields_ = [(n, C.c_uint8) for n in ("want", "good", "seq", "asked")] + [(n, C.c_bool) for n in ("heard", "valid", "moved")] + \
        [(n, C.c_uint32) for n in ("t_heard", "t_moved", "t_asked")]


@functools.cache
def lib():
    p = Path(os.environ.get("ALINK_OUT", HERE / "_work")) / "liblr.so"
    if not p.exists():
        raise FileNotFoundError(f"{p}: run native/build.sh")
    x = C.CDLL(str(p))
    x.lk_init.argtypes = [C.POINTER(Lk)]
    x.lk_heard.argtypes = [C.POINTER(Lk), C.c_uint32, C.c_uint32, C.c_bool, C.c_uint32]
    x.lk_say.argtypes = x.lk_choose.argtypes = [C.POINTER(Lk), C.c_uint32]
    x.lk_say.restype, x.lk_choose.restype, x.lk_take.restype = C.c_uint16, C.c_uint8, C.c_bool
    x.lk_take.argtypes = [C.POINTER(Lk), C.c_uint16, C.c_uint32]
    return x


def encode(sig: int, voice: bytes):
    """-> 184 dibits"""
    d = (C.c_uint8 * 184)()
    lib().lr_encode(C.c_uint16(sig), voice, d)
    return np.frombuffer(d, np.uint8).copy()


def decode(levels):
    """Levels (+3 = 3.0) -> (accepted, sig, voice, channel bits off the path)"""
    y = np.clip(np.round(np.asarray(levels) * 32), -127, 127).astype(np.int8)
    w, s, v, o = (C.c_uint64 * 256)(), C.c_uint16(), (C.c_uint8 * 12)(), C.c_uint16()
    r = lib().lr_decode(w, y.tobytes(), C.byref(s), v, C.byref(o))
    return r >= 0, s.value, bytes(v), o.value
