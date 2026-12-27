# SPDX-License-Identifier: MIT
"""The prototype slow-FSK detector (native/lrdet.c), compiled for this computer, and its sync pattern."""
import ctypes as C, functools, os, subprocess
import numpy as np
import path_model as pm

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NSYNC, FULL = 16, 16 * 255


@functools.cache
def lib(sub=4):
    os.makedirs(os.path.join(HERE, "build"), exist_ok=True)
    so = os.path.join(HERE, "build", f"lrdet{sub}-{os.getpid()}.so")
    subprocess.run(["cc", "-shared", "-fPIC", "-O2", f"-DSUB={sub}", "-o", so, os.path.join(HERE, "native", "lrdet.c")], check=True)
    x = C.CDLL(so)
    os.unlink(so)
    x.lrdet_run.restype = C.c_uint16
    return x


@functools.cache
def pattern(seed=1, tries=20000):
    """16 symbols of four tones, each four times and each once in the first four: the fewest hits against its own shifts in time and tone."""
    rng = np.random.default_rng(seed)
    best = (99, None)
    for _ in range(tries):
        p = np.concatenate([rng.permutation(4), rng.permutation(np.repeat(np.arange(4), 3))])
        worst = max(np.count_nonzero(p[t:] == p[:NSYNC - t] + s) for t in range(1, 12) for s in range(-3, 4))
        if worst < best[0]:
            best = (worst, tuple(int(v) for v in p))
    return best


def run(counts, rate, dev, gain=.5, sub=4, block=256):
    """Best score of each block (of FULL), its carrier offset in Hz the sample it ended at, and the pattern's share of 255."""
    x = lib(sub)
    st = (C.c_uint8 * (x.lrdet_bytes() + 8))()
    k = round(2 ** 32 / (pm.COUNTS_PER_HZ * gain * pm.FT))
    tone = (C.c_uint8 * NSYNC)(*[10 + round((-dev + 2 * dev / 3 * t) / 31.25) for t in pattern()[1]])
    x.lrdet_open(st, k, round(pm.FT / 2 / rate), tone)
    c = np.ascontiguousarray(counts, np.int16)
    out = np.zeros((len(c) // block, 4), np.int64)
    o, t, h = C.c_uint8(), C.c_uint32(), C.c_uint8()
    for i in range(len(out)):
        s = x.lrdet_run(st, c[i * block:].ctypes.data_as(C.c_void_p), block, C.byref(o), C.byref(t), C.byref(h))
        out[i] = s, (o.value - 32) * 31.25, t.value, h.value
    return out
