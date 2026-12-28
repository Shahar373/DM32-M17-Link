# SPDX-License-Identifier: MIT
"""Phase 1's decoder is C. Where there is no C compiler (a plain Windows computer) the same algorithm in numpy takes its place; only what the laboratory needs:
CRC and Viterbi. tests/test_nocc.py compares both bit by bit."""
import functools
import os
import shutil

import numpy as np

from lrd import fec


def crc(b, n=16):
    mask, r = (1 << n) - 1, (1 << n) - 1
    for v in np.asarray(b, np.uint8).tolist():
        t = (r >> (n - 1) & 1) ^ v
        r = (r << 1) & mask
        if t:
            r ^= fec.CRCS[n]
    return fec.bits(r, n)


@functools.cache
def _signs(gens):
    k = max(g.bit_length() for g in gens)
    s = 1 << (k - 1)
    t = np.arange(s)
    p = (t << 1) & (s - 1)
    out = []
    for x in (0, 1):
        r = ((t >> (k - 2)) << (k - 1)) | p | x
        out.append(np.array([[1. - 2. * (bin(int(v) & g).count("1") & 1) for g in gens] for v in r]))
    return k, s, p, out


def viterbi(llr, gens, tb=False):
    k, s, p, sg = _signs(tuple(gens))
    L = np.asarray(llr, np.float64).reshape(-1, len(gens))
    T = len(L)
    wrap = min(T, 8 * k) if tb else 0
    a = np.zeros(s) if tb else np.where(np.arange(s) == 0, 0., -1e30)
    n = T + 2 * wrap
    tr = np.empty((n, s), bool)
    for i in range(n):
        l = L[(i - wrap) % T]
        u, v = a[p] + sg[0] @ l, a[p | 1] + sg[1] @ l
        tr[i] = v > u
        a = np.maximum(u, v)
        a -= a.max()
    q, out = int(a.argmax()) if tb else 0, np.zeros(T, np.uint8)
    for i in range(n - 1, -1, -1):
        if 0 <= i - wrap < T:
            out[i - wrap] = q >> (k - 2)
        q = ((q << 1) & (s - 1)) | int(tr[i, q])
    return out


def install(force=False):
    """-> True when the numpy versions are in use"""
    if not force and os.name != "nt" and (shutil.which("cc") or list(fec.OUT.glob("fec-*.so"))):
        return False
    fec.crc, fec.viterbi = crc, viterbi
    return True
