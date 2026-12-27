# SPDX-License-Identifier: MIT
"""RadioFoundry's receiver, compiled for this computer from the pinned tree and called from Python. Read only: nothing is changed there.

Needs firmware/_work/pr (firmware/scripts/fetch_radiofoundry.sh and a build, which puts the overlays on).
"""
import ctypes as C, functools, os, subprocess
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TREE = os.path.join(HERE, "..", "..", "..", "firmware", "_work", "pr")
SRC = ["air/air_framer.c", "air/air_softmodem.c", "m17/m17_air.c", "m17/m17_rx.c", "m17/m17_engine.c", "m17/m17_frame.c",
       "m17/m17_packet.c", "m17/m17_bert.c", "fec/conv.c", "fec/golay.c"]


class Counts(C.Structure):
    _fields_ = [(n, C.c_int32) for n in ("locks", "rejects", "lsf", "calls", "packets", "crc_fail", "voice")]


@functools.cache
def lib():
    os.makedirs(os.path.join(HERE, "build"), exist_ok=True)
    so = os.path.join(HERE, "build", f"harness{os.getpid()}.so")
    core = os.path.join(TREE, "core")
    subprocess.run(["cc", "-shared", "-fPIC", "-O2", "-std=gnu11", "-w", "-DCONFIG_M17=1", "-DCONFIG_M17_PACKET=1",
                    "-I" + core, "-I" + os.path.join(core, "m17"), "-I" + os.path.join(TREE, "hal"), "-I" + os.path.join(TREE, "drivers"),
                    "-o", so, os.path.join(HERE, "native", "harness.c")] + [os.path.join(core, s) for s in SRC], check=True)
    x = C.CDLL(so)
    os.unlink(so)
    return x


def i16(k):
    return np.ascontiguousarray(k, np.int16)


def fit(rate, levels, lo=0, hi=3000):
    return lib().h_fit(rate, levels, lo, hi)


def pack(dibits):
    d = np.concatenate([np.asarray(dibits, np.uint8), np.zeros(-len(dibits) % 4, np.uint8)]).reshape(-1, 4)
    return (d[:, 0] << 6 | d[:, 1] << 4 | d[:, 2] << 2 | d[:, 3]).astype(np.uint8)


def unpack(b):
    b = np.asarray(b, np.uint8)
    return np.stack([b >> 6, b >> 4 & 3, b >> 2 & 3, b & 3], 1).ravel()


LEVEL = np.array([1, 3, -1, -3])        # by dibit


def soft(rate, levels, sync, counts, shape=3):
    """Soft symbols of any profile; (values, syncs found, index of the first one's first symbol)."""
    k, s = i16(counts), pack(sync)
    out, a, b = np.zeros(len(k) * rate // 8000 + 64, np.int8), C.c_int(), C.c_int()
    n = lib().h_soft(rate, levels, shape, s.ctypes.data_as(C.c_void_p), len(sync), k.ctypes.data_as(C.c_void_p), len(k),
                     out.ctypes.data_as(C.c_void_p), len(out), C.byref(a), C.byref(b))
    return (None, 0, -1) if n < 0 else (out[:n], a.value, b.value)


def m17(counts):
    k, c = i16(counts), Counts()
    lib().h_m17(k.ctypes.data_as(C.c_void_p), len(k), C.byref(c))
    return {n: getattr(c, n) for n, _ in Counts._fields_}


def frames(counts, data, limit=127):
    """[syncs found, frames right from sliced bits, right from soft values held to +-limit]"""
    k, d, o = i16(counts), np.asarray(data, np.uint8), (C.c_int32 * 3)()
    lib().h_frames(k.ctypes.data_as(C.c_void_p), len(k), d.ctypes.data_as(C.c_void_p), limit, o)
    return list(o)


def packet_payload(data):
    d, o = np.asarray(data, np.uint8), np.zeros(46, np.uint8)
    lib().h_packet_payload(d.ctypes.data_as(C.c_void_p), o.ctypes.data_as(C.c_void_p))
    return unpack(o)


def packet_tx(data):
    d, o = np.frombuffer(bytes(data), np.uint8), np.zeros(4096, np.uint8)
    n = lib().h_packet_tx(d.ctypes.data_as(C.c_void_p), len(d), o.ctypes.data_as(C.c_void_p), len(o))
    return unpack(o[:n])
