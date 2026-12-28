# SPDX-License-Identifier: MIT
"""Tables, host library and test harness for lrdm.c; with the radio's own compiler also its sizes. usage: build.py sizes CSKY_BIN_DIR"""
import ctypes as C
import functools
import hashlib
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.special import i0e

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent.parent / "src")]
from lrd import fec, modem as X, radio as R  # noqa: E402

WORK = HERE.parents[1] / "_work" / "native"
VARIANTS = {"30": [], "60": ["TONE_N=160"], "30-lean": ["DEPTH=64", "BLOCK=16"], "60-lean": ["TONE_N=160", "DEPTH=64", "BLOCK=16"], "60-narrow": ["TONE_N=160", "DEPTH=64", "BLOCK=16", "SPAN_HZ=550"], "30-K7": ["CONS=7", "DEPTH=64", "BLOCK=16"]}


def equaliser(n=7, top=3000.):
    """Undoes the audio response with n taps, 1024 = one, exactly one at zero frequency: an error there would be an error of the phase"""
    w, k = 2 * np.pi * np.linspace(0, top, 200) / 8000, (n - 1) // 2
    g = 10 ** (-(np.interp(w * 4000 / np.pi, R.AUDIO_HZ, R.AUDIO_DB) - R.AUDIO_DB[0]) / 20)
    c = np.round(1024 * np.linalg.lstsq(2 * (np.cos(np.outer(w, np.arange(1, k + 1))) - 1) / g[:, None], 1 - 1 / g, rcond=None)[0])
    return np.r_[c[::-1], 1024 - 2 * c.sum(), c]


def tables():
    c = lambda t, n, v: f"static const {t} {n}[{len(v)}] = {{ {', '.join(str(int(round(x))) for x in v)} }};\n"        # noqa: E731
    x = np.arange(134)
    l = 2. ** ((x - 48) / 16)
    h = signal.firwin(24, 1330, fs=8000, window=("kaiser", 4))
    s = "// SPDX-License-Identifier: MIT\n// written by build.py\n"
    s += c("int16_t", "SIN", 16384 * np.sin(2 * np.pi * np.arange(320) / 256)) + c("int16_t", "FIR", h / h.sum() * 32768)
    s += c("uint8_t", "LG16", [0] + [16 * np.log2(v) for v in range(1, 32)]) + c("uint16_t", "LNI0", 16 * (np.log(i0e(l)) + l)) + c("uint8_t", "LSE", 16 * np.log1p(np.exp(-np.arange(64) / 16)))
    s += c("uint16_t", "EXPN", 32767 * np.exp(-np.arange(160) / 16)) + c("uint16_t", "PRIOR", np.maximum(1, 32767 * np.exp(-.5 * (np.arange(5) / 6 / .15) ** 2) / 2.26))
    s += c("int16_t", "EQUAL", equaliser())
    p = HERE / "lrdm_tables.h"
    if not p.exists() or p.read_text() != s:
        p.write_text(s)


class Fmt(C.Structure):
    _fields_ = [("nsym", C.c_uint16), ("k", C.c_uint16)]


class Par(C.Structure):
    _fields_ = [("turn", C.c_uint32), ("word", C.c_uint8 * 8), ("last", (C.c_uint8 * 8) * 6), ("format", Fmt * 6), ("formats", C.c_uint8), ("gens", C.c_uint16 * 3)]


@functools.cache
def lib(variant):
    tables()
    src = (HERE / "lrdm.c").read_bytes() + (HERE / "lrdm_tables.h").read_bytes() + repr(VARIANTS[variant]).encode()
    WORK.mkdir(parents=True, exist_ok=True)
    so = WORK / f"lrdm-{hashlib.sha256(src).hexdigest()[:12]}.so"
    if not so.exists():
        t = so.with_suffix(f".{__import__('os').getpid()}")
        subprocess.run(["cc", "-O2", "-std=gnu11", "-Wall", "-Wextra", "-fno-strict-aliasing", "-shared", "-fPIC", *(f"-D{d}" for d in VARIANTS[variant]), "-o", str(t), str(HERE / "lrdm.c")], check=True)
        t.replace(so)
    x = C.CDLL(str(so))
    x.lrd_bytes.restype = C.c_uint32
    return x


class Rx:
    """The C receiver, fed with int16 samples. modes: the formats it knows (all of one tone length)."""
    def __init__(self, variant, modes, counts=5.8):
        self.l, self.modes = lib(variant), modes
        p = self.par = Par()
        p.turn = int(round(2 ** 32 / counts / 8000 * 10 ** (-R.AUDIO_DB[0] / 20)))
        reps = modes[0].reps
        p.word[:] = X.word(reps).tolist()
        for i, m in enumerate(modes):
            p.last[i][:] = m.fronts[-8:].tolist()
            p.format[i].nsym, p.format[i].k = m.nsym, m.k
        p.formats, p.gens[:] = len(modes), modes[0].gens
        self.mem = C.create_string_buffer(self.l.lrd_bytes(0))
        self.l.lrd_open(self.mem, C.byref(p))

    def feed(self, x):
        """-> [(event, format, bits)]; after a message the receiver searches again."""
        x, i, out, ev = np.ascontiguousarray(x, np.int16), 0, [], C.c_int()
        while i < x.size:
            i += self.l.lrd_push(self.mem, x[i:].ctypes.data_as(C.c_void_p), min(x.size - i, 1 << 20), C.byref(ev))
            if ev.value:
                m = self.modes[self.l.lrd_info(self.mem, 0)]
                b = None
                if ev.value == 2:
                    q = np.zeros(72, np.uint8)
                    self.l.lrd_bits(self.mem, q.ctypes.data_as(C.c_void_p))
                    b = np.unpackbits(q)[:m.k]
                    self.l.lrd_restart(self.mem)
                out.append(("open" if ev.value == 1 else "done", m, b, i / 8000, self.l.lrd_info(self.mem, 2), C.c_int32(self.l.lrd_info(self.mem, 3)).value * 8000 / 3 / 2 ** 32))
        return out


def sizes(csky):
    tables()
    WORK.mkdir(parents=True, exist_ok=True)
    rows = []
    for v, d in VARIANTS.items():
        o = WORK / f"csky-{v}.o"
        subprocess.run([f"{csky}/csky-elf-gcc", "-mcpu=ck803s", "-O2", "-std=gnu11", "-ffunction-sections", "-fno-strict-aliasing", "-fstack-usage", *(f"-D{q}" for q in d), "-c", "-o", str(o), str(HERE / "lrdm.c")], check=True)
        t = subprocess.run([f"{csky}/csky-elf-size", str(o)], check=True, capture_output=True, text=True).stdout.split("\n")[1].split()
        su = {m[1]: int(m[2]) for m in re.finditer(r":(\w+)\t(\d+)\t", o.with_suffix(".su").read_text())}
        l = lib(v)
        g = [l.lrd_bytes(i) for i in range(6)]
        g32 = subprocess.run([f"{csky}/csky-elf-gcc", "-mcpu=ck803s", "-O2", "-std=gnu11", "-S", "-o", "-", "-x", "c", "-", f"-I{HERE}", *(f"-D{q}" for q in d)], input=f'#include "{HERE}/lrdm.c"\nchar probe[sizeof(lrd_t)];', check=True, capture_output=True, text=True).stdout
        real = int(re.search(r"\.comm\s+probe,\s*(\d+)|\.size\s+probe,\s*(\d+)", g32)[1] or re.search(r"\.size\s+probe,\s*(\d+)", g32)[1])
        deep = su.get("lrd_push", 0) + max(su.get("search", 0) + max(su.get("decide", 0), su.get("fft", 0), su.get("evidence", 0)), su.get("track", 0) + su.get("median", 0), su.get("decode", 0))
        rows.append(dict(variant=v, settings=" ".join(d) or "as phase 1", ram_bytes=real, finder=g[1], tracker=g[2], decoder=g[3], soft_bits=g[4], samples_kept=g[5], code_and_tables_flash=int(t[0]), static_data=int(t[1]) + int(t[2]), stack_worst=deep,
                         stack_by_function=" ".join(f"{k}:{n}" for k, n in su.items() if n >= 40)))
    return rows


if __name__ == "__main__":
    for r in sizes(sys.argv[2]):
        print(r)
