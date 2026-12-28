# SPDX-License-Identifier: MIT
"""Tables, host libraries and the Python side of the C receiver. usage: build.py   writes the tables and compiles every variant"""
import ctypes as C
import functools
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.special import i0e

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
sys.path[:0] = [str(LAB / "phase2"), str(LAB / "src")]
from lrd import fec, modem as X, radio as R, text as T  # noqa: E402

WORK = LAB / "_work" / "native3"
SRC = ("lrd_rx.c", "lrd_code.c", "lrd_msg.c", "lrd_link.c")
REPS, FS = 96, 8000
CODES = {(9, 3): fec.K9_3, (9, 2): fec.K9, (7, 3): fec.K7_3, (7, 2): fec.K7}
VARIANTS = {                                            # name -> macros. "k9" is the candidate, the others are what it is compared with
    "k9": {}, "k9-deep": dict(DEPTH=96, BLOCK=32), "k9-48": dict(DEPTH=48, BLOCK=8), "k9-half": dict(RATE=2), "k9-half-48": dict(RATE=2, DEPTH=48, BLOCK=8),
    "k7": dict(CONS=7), "k7-48": dict(CONS=7, DEPTH=48, BLOCK=8), "k7-half": dict(CONS=7, RATE=2, DEPTH=48, BLOCK=8),
    "k9-tight": dict(DEPTH=48, BLOCK=8, PACK=1),        # its decoder fits into the finder's room: the whole receiver is as large as the search
    "k9-tight-700": dict(DEPTH=48, BLOCK=8, PACK=1, SPAN_HZ=700), "k9-tight-450": dict(DEPTH=48, BLOCK=8, PACK=1, SPAN_HZ=450)}


def code_of(variant):
    v = VARIANTS[variant]
    return CODES[v.get("CONS", 9), v.get("RATE", 3)]


def equaliser(n=7, top=3000.):
    """Undoes the audio response with n taps, 1024 = one, exactly one at zero frequency"""
    w, k = 2 * np.pi * np.linspace(0, top, 200) / FS, (n - 1) // 2
    g = 10 ** (-(np.interp(w * FS / 2 / np.pi, R.AUDIO_HZ, R.AUDIO_DB) - R.AUDIO_DB[0]) / 20)
    c = np.round(1024 * np.linalg.lstsq(2 * (np.cos(np.outer(w, np.arange(1, k + 1))) - 1) / g[:, None], 1 - 1 / g, rcond=None)[0])
    return np.r_[c[::-1], 1024 - 2 * c.sum(), c]


def arr(t, n, v):
    return f"static const {t} {n}[{len(v)}] = {{ {', '.join(str(int(round(x))) for x in v)} }};\n"


def branch(k, g):
    """Coded bits of the branch from state 2 j with input 0"""
    return [sum((bin(2 * j & q).count("1") & 1) << i for i, q in enumerate(g)) for j in range(1 << (k - 2))]


def put(path, s):
    if not path.exists() or path.read_text() != s:
        t = path.with_suffix(f".{os.getpid()}")
        t.write_text(s)
        t.replace(path)


def tables():
    head = "// SPDX-License-Identifier: MIT\n// written by build.py\n"
    l = 2. ** ((np.arange(134) - 48) / 16)
    h = signal.firwin(15, FS / 4, fs=FS, window=("kaiser", 3.))
    h = np.r_[h[7], h[8::2]]
    h = h / (h[0] + 2 * h[1:].sum()) * 16384 * 120 / 128
    s = head + arr("int16_t", "SIN", 16384 * np.sin(2 * np.pi * np.arange(320) / 256)) + arr("int16_t", "FIR", h) + arr("int16_t", "EQUAL", equaliser()[:4])
    s += arr("uint8_t", "LG16", [0] + [16 * np.log2(v) for v in range(1, 32)]) + arr("uint16_t", "LNI0", 16 * (np.log(i0e(l)) + l)) + arr("uint8_t", "LSE", 16 * np.log1p(np.exp(-np.arange(64) / 16)))
    s += arr("uint16_t", "EXPN", 32767 * np.exp(-np.arange(160) / 16)) + arr("uint16_t", "PRIOR", np.maximum(1, 32767 * np.exp(-.5 * (np.arange(5) / 6 / .15) ** 2) / 2.26))
    for i, ((k, r), g) in enumerate(CODES.items()):
        s += f"#{'el' if i else ''}if CONS == {k} && RATE == {r}\n" + arr("uint8_t", "BRANCH", branch(k, g))
    put(HERE / "lrd_tables.h", s + "#endif\n")
    b = (T.DATA / "text_o2s.tbl").read_bytes(), (T.DATA / "text_o1.tbl").read_bytes()
    s = head + f"#ifndef TEXT_ORDER\n#define TEXT_ORDER 1\n#endif\n#define TEXT_SYMS {T.NS}\n" + arr("uint16_t", "TEXT_CODE", [0, 0] + [ord(c) for c in T.SYMS[2:]])
    for i, x in enumerate(b):
        o, n = x[0], int.from_bytes(x[1:5], "little")
        assert o == 2 - i
        s += f"#{'el' if i else ''}if TEXT_ORDER == {o}\n#define TEXT_CONTEXTS {n}\n" + arr("uint8_t", "TEXT_MODEL", x)
    put(HERE / "lrd_text_tables.h", s + "#endif\n")


def defs(variant, order=2):
    t = lambda a: ",".join(str(int(v)) for v in np.ravel(a))                                    # noqa: E731
    last = "},{".join(t(w) for w in X.last_words(REPS))
    d = dict(VARIANTS[variant], TEXT_ORDER=order, LRD_FRONT=96, LRD_WORD_TONES=t(X.word(REPS)), LRD_LAST_TONES="{" + last + "}", LRD_GENS=t(code_of(variant)))
    return [f"-D{k}={v}" for k, v in d.items()]


class Fmt(C.Structure):
    _fields_ = [("nsym", C.c_uint16), ("k", C.c_uint16)]


class Par(C.Structure):
    _fields_ = [("turn", C.c_uint32), ("hp", C.c_uint16), ("formats", C.c_uint8), ("format", Fmt * 6)]


@functools.cache
def lib(variant="k9", order=2):
    tables()
    src = b"".join((HERE / f).read_bytes() for f in (*SRC, "lrd50.h", "harness.c", "lrd_tables.h", "lrd_text_tables.h")) + repr(defs(variant, order)).encode()
    WORK.mkdir(parents=True, exist_ok=True)
    so = WORK / f"lrd50-{hashlib.sha256(src).hexdigest()[:12]}.so"
    if not so.exists():
        t = so.with_suffix(f".{os.getpid()}")
        subprocess.run(["cc", "-O2", "-std=gnu11", "-Wall", "-Wextra", "-Wshadow", "-shared", "-fPIC", *defs(variant, order), "-o", str(t), *(str(HERE / f) for f in (*SRC, "harness.c"))], check=True)
        t.replace(so)
    x = C.CDLL(str(so))
    x.lrd_crc.restype, x.lrd_unseal.restype = C.c_uint32, C.c_bool
    x.h_f0.restype = C.c_double
    return x


def par(formats, counts=5.8, hp_hz=0.):
    p = Par()
    p.turn = int(round(2 ** 32 / counts / FS / 16 * 10 ** (-R.AUDIO_DB[0] / 20)))
    p.hp = int(round(2 ** 20 * 2 * np.pi * hp_hz / FS))
    p.formats = len(formats)
    for i, (n, k) in enumerate(formats):
        p.format[i].nsym, p.format[i].k = n, k
    return p


EVENTS = ("nothing", "open", "done", "dropped", "heard", "silent")


class Ev(C.Structure):
    _fields_ = [("what", C.c_int32), ("fmt", C.c_int32), ("at", C.c_uint32), ("start", C.c_uint32), ("hz", C.c_float), ("erased", C.c_int32), ("coded_bits", C.c_uint8 * 72), ("tag", (C.c_int8 * 4) * 16)]


class Rx:
    """The C receiver, fed the way a radio would: blocks of 256 samples, and gaps between them."""
    def __init__(self, formats, variant="k9", counts=5.8, hp_hz=0.):
        self.l, self.formats = lib(variant), formats
        self.par = par(formats, counts, hp_hz)
        self.mem = C.create_string_buffer(self.l.lrd_sizes(0))
        self.l.lrd_open(self.mem, C.byref(self.par))
        self.clock, self.count = C.c_uint32(0), 0

    def feed(self, x, block=256, most=4096):
        """-> events; .at and .start in samples of 8 kHz since the beginning"""
        x, e = np.ascontiguousarray(x, np.int16), (Ev * most)()
        n = self.l.h_feed(self.mem, x.ctypes.data_as(C.c_void_p), x.size, block, C.byref(self.clock), e, most)
        self.count += n
        return [e[i] for i in range(min(n, most))]

    def gap(self, lost, unknown=False):
        ev = self.l.lrd_gap(self.mem, -1 if unknown else int(lost))
        self.clock.value += int(lost)
        return ev

    def listen(self, pair, msg, skip=0):
        self.l.lrd_listen(self.mem, C.c_uint32(pair), msg, C.c_uint32(skip))

    def info(self, e, pair):
        """Information bits of a finished message when the CRC fits this pair, else None"""
        k = self.formats[e.fmt][1]
        b = bytes(e.coded_bits)
        return np.unpackbits(np.frombuffer(b, np.uint8))[:k - 24] if self.l.lrd_unseal(b, k, C.c_uint32(pair)) else None

    def soft(self):
        k = self.formats[self.l.h_fmt(self.mem)][1] * VARIANTS_RATE(self.l)
        s = np.zeros(k, np.int8)
        self.l.h_soft(self.mem, s.ctypes.data_as(C.c_void_p), k)
        return s


def VARIANTS_RATE(x):
    return x.h_rate()


def tones(formats, fmt, info, pair, msg, variant="k9"):
    """The C sender's tones"""
    l, p = lib(variant), par(formats)
    k = formats[fmt][1]
    b = np.zeros(72, np.uint8)
    b[:(k - 24 + 7) // 8] = np.packbits(info)
    q = b.ctypes.data_as(C.c_void_p)
    l.lrd_seal(q, k, C.c_uint32(pair))
    out = np.zeros(4000, np.uint8)
    n = l.h_tones(C.byref(p), fmt, q, C.c_uint32(pair), msg, out.ctypes.data_as(C.c_void_p))
    return out[:n].astype(int)


def answer(pair, msg):
    out = np.zeros(144, np.uint8)
    lib().lrd_sequence(b"answer ", C.c_uint32(pair), msg, 1, out.ctypes.data_as(C.c_void_p), 144)
    return out.astype(int)


if __name__ == "__main__":
    for v in VARIANTS:
        print(v, [lib(v).lrd_sizes(i) for i in range(12)])
