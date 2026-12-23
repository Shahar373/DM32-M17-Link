# SPDX-License-Identifier: MIT
"""ctypes view of the C port (native/build.sh -> _work/native/libhd.so): the code the firmware profile compiles, run on this computer."""
from __future__ import annotations

import ctypes as C
import functools

import numpy as np

from .hdproto import SYNC
from .wave import MAP4

from pathlib import Path

BUILD = Path(__file__).resolve().parents[1] / "_work" / "native"
KINDS = {1: "header", 2: "late_entry", 3: "voice", 4: "voice_lost", 5: "end"}
ENDS = ("last", "eot", "lost", "reset", "identity")
STATS = ("headers", "header_fail", "header_combined", "late", "record_fail", "unsupported", "frames", "bad", "missed", "muted", "refused", "errs_sum",
         "errs_peak", "last_n", *(f"end_{e}" for e in ENDS))


class Event(C.Structure):
    _fields_ = [("kind", C.c_int32), ("arg", C.c_int32), ("data", C.c_uint8 * 24)]


@functools.cache
def lib(name="libhd.so"):
    p = BUILD / name
    if not p.exists():
        raise FileNotFoundError(f"{p}: run native/build.sh")
    L = C.CDLL(str(p))
    if name == "libhd.so":
        L.hd_host_open.restype = L.hd_host_stats.restype = C.c_void_p
        for f in (L.hd_host_close, L.hd_host_lost, L.hd_host_reset, L.hd_host_stats, L.hd_host_unit, L.hd_host_events):
            f.argtypes = None
    return L


def b6(v: int) -> bytes:
    return v.to_bytes(6, "big")


def _sym(d):
    return MAP4[np.frombuffer(d, np.uint8)].astype(int)


def header(dst, src, version=1, kind=0, codec=1, flags=0, session=0, meta=bytes(12)):
    out = C.create_string_buffer(192)
    lib().hd_tx_header(b6(dst), b6(src), version, kind, codec, flags, session, meta, out)
    return _sym(out.raw)


def voice(bits, sig: int):
    out = C.create_string_buffer(192)
    lib().hd_tx_voice(np.packbits(np.asarray(bits, np.uint8).reshape(2, 88), 1).tobytes(), sig, out)
    return _sym(out.raw)


def record(dst, src, version=1, codec=1):
    out = C.create_string_buffer(15)
    lib().hd_tx_record(b6(dst), b6(src), version, codec, out)
    return out.raw


def burst(dst, src, pairs, session=0):
    """pairs: (N, 176) bits or 22 N bytes."""
    p = pairs if isinstance(pairs, bytes) else np.packbits(np.asarray(pairs, np.uint8).reshape(-1, 88), 1).tobytes()
    n = len(p) // 22
    out = C.create_string_buffer(192 * (n + 5))
    k = lib().hd_tx_burst(b6(dst), b6(src), session, p, n, out, len(out))
    assert k
    return _sym(out.raw[:k])


def i8(L):
    L = np.asarray(L)
    assert np.abs(L).max() <= 127
    return L.astype(np.int8).tobytes()


def header_decode(L):
    out = C.create_string_buffer(31)
    e = lib().hd_host_header_decode(i8(L), out)
    return np.unpackbits(np.frombuffer(out.raw, np.uint8))[:240], e


def voice_decode(L):
    sig, out = C.c_uint16(), C.create_string_buffer(22)
    e = lib().hd_host_voice_decode(i8(L), C.byref(sig), out)
    return np.unpackbits(np.frombuffer(out.raw, np.uint8)), sig.value, e


def llr(soft, name, level=0, offset=0):
    """The firmware's likelihoods from 192 modem values (+3 = 96) -> (L, level, offset) or None."""
    a, b, L = C.c_int16(level), C.c_int16(offset), np.zeros(368, np.int8)
    ok = lib().m17hd_llr(i8(soft), SYNC[name] if name else 0, C.byref(a), C.byref(b), L.ctypes.data_as(C.c_void_p))
    return (L, a.value, b.value) if ok & 1 else None


class Rx:
    def __init__(self):
        self.h = C.c_void_p(lib().hd_host_open())
        self.t = 0

    def __del__(self):
        lib().hd_host_close(self.h)

    def unit(self, soft, name=None, t=None):
        self.t = self.t + 40000 if t is None else t
        return bool(lib().hd_host_unit(self.h, SYNC[name] if name else 0, i8(np.clip(np.round(soft), -127, 127)), C.c_uint32(self.t)) & 1)

    def lost(self):
        lib().hd_host_lost(self.h)

    def reset(self):
        lib().hd_host_reset(self.h)

    def events(self):
        n = lib().hd_host_events(self.h, None, 0)
        e = (Event * max(n, 1))()
        n = lib().hd_host_events(self.h, e, len(e))
        out = []
        for x in e[:n]:
            d = {"event": KINDS[x.kind]}
            if x.kind in (1, 2):
                d |= {"dst": int.from_bytes(bytes(x.data[:6]), "big"), "src": int.from_bytes(bytes(x.data[6:12]), "big"), "codec": x.arg}
            elif x.kind == 3:
                d["bits"] = np.unpackbits(np.frombuffer(bytes(x.data[:22]), np.uint8))
            elif x.kind == 5:
                d["why"] = ENDS[x.arg]
            out.append(d)
        return out

    def stats(self):
        p = C.cast(C.c_void_p(lib().hd_host_stats(self.h)), C.POINTER(C.c_uint32 * len(STATS)))
        return dict(zip(STATS, p.contents))
