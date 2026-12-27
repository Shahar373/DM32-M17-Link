# SPDX-License-Identifier: MIT
"""Codes for short blocks behind one interface: encode(info bits) -> coded bits, decode(LLRs) -> (bits, accepted). LLR > 0 means bit 0."""
from __future__ import annotations

import ctypes as C
import functools
import hashlib
import subprocess
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "_work"
K5 = (0o23, 0o35)
K7 = (0o171, 0o133)
K7_3 = (0o171, 0o165, 0o133)
K7_4 = (0o173, 0o167, 0o135, 0o111)
K9 = (0o561, 0o753)
K9_3 = (0o557, 0o663, 0o711)
K9_4 = (0o765, 0o671, 0o513, 0o473)
K11 = (0o2335, 0o3661)
CRCS = {8: 0x07, 11: 0x621, 12: 0x80F, 14: 0x2757, 16: 0x1021, 20: 0x8359F, 24: 0x864CFB, 32: 0x04C11DB7}


@functools.cache
def lib():
    src = HERE / "fec.c"
    so = OUT / f"fec-{hashlib.sha256(src.read_bytes()).hexdigest()[:12]}.so"
    if not so.exists():
        OUT.mkdir(exist_ok=True)
        tmp = so.with_suffix(f".{__import__('os').getpid()}")
        subprocess.run(["cc", "-O3", "-march=native", "-std=gnu11", "-Wall", "-shared", "-fPIC", "-o", str(tmp), str(src), "-lm"], check=True)
        tmp.replace(so)
    x = C.CDLL(str(so))
    x.crcb.restype = C.c_uint
    return x


def _p(a):
    return a.ctypes.data_as(C.c_void_p)


def bits(v, n):
    return np.array([v >> (n - 1 - i) & 1 for i in range(n)], np.uint8)


def crc(b, n=16):
    """CRC of n bits, init all ones, as bits."""
    b = np.ascontiguousarray(b, np.uint8)
    return bits(lib().crcb(_p(b), b.size, n, C.c_uint(CRCS[n])), n)


def crc_ok(b, n):
    return bool((crc(b[:-n], n) == b[-n:]).all())


def conv(u, gens, tb=False):
    k = max(g.bit_length() for g in gens)
    u = np.asarray(u, np.uint8)
    p = np.concatenate([u[-(k - 1):] if tb else np.zeros(k - 1, np.uint8), u])
    out = np.zeros((u.size, len(gens)), np.uint8)
    for j, g in enumerate(gens):
        for d in range(k):
            if g >> (k - 1 - d) & 1:
                out[:, j] ^= p[k - 1 - d:p.size - d]
    return out.ravel()


def viterbi(llr, gens, tb=False):
    L = np.ascontiguousarray(llr, np.float32)
    T, out = L.size // len(gens), np.zeros(L.size // len(gens), np.uint8)
    lib().vit(_p(L), T, len(gens), max(g.bit_length() for g in gens), (C.c_int * len(gens))(*gens), int(tb), _p(out))
    return out


def viterbi_i8(llr, gens, depth=96):
    """Fixed point, zero tail. llr: int8."""
    L = np.ascontiguousarray(llr, np.int8)
    T, out = L.size // len(gens), np.zeros(L.size // len(gens), np.uint8)
    lib().vit_i8(_p(L), T, len(gens), max(g.bit_length() for g in gens), (C.c_int * len(gens))(*gens), depth, _p(out))
    return out


def spread(m, n):
    """n output positions over m mother bits, evenly: which mother bit each sent bit is. n < m punctures, n > m repeats."""
    if n >= m:
        return np.arange(n) * m // n if n % m else np.tile(np.arange(m), n // m)
    return np.sort(np.argsort(np.arange(m) * 0.6180339887498949 % 1., kind="stable")[:n])        # golden ratio: no generator is dropped throughout


class Conv:
    """info (CRC included) -> n bits; tail-biting by default, so no tail is paid for."""
    def __init__(self, k, n, gens, tb=True, crc=16):
        self.k, self.n, self.gens, self.tb, self.crc = k, n, gens, tb, crc
        self.tail = 0 if tb else max(g.bit_length() for g in gens) - 1
        self.mother = (k + self.tail) * len(gens)
        self.map = spread(self.mother, n)
        self.name = f"conv K{max(g.bit_length() for g in gens)} 1/{len(gens)}{' tb' if tb else ''}"

    def encode(self, u):
        return conv(np.concatenate([u, np.zeros(self.tail, np.uint8)]), self.gens, self.tb)[self.map]

    def decode(self, L):
        m = np.zeros(self.mother)
        np.add.at(m, self.map, L)
        u = viterbi(m, self.gens, self.tb)[:self.k]
        return u, not self.crc or crc_ok(u, self.crc)


class Polar:
    """CRC-aided list decoding; polarisation-weight order (beta = 2^(1/4)); shortened (n < N) or repeated."""
    def __init__(self, k, n, L=8, crc=16):
        m = int(np.ceil(np.log2(n)))
        if n < 1.125 * 2 ** (m - 1) and k / n < 9 / 16:
            m -= 1
        self.k, self.n, self.m, self.L, self.crc, N = k, n, m, L, crc, 2 ** m
        w = sum(((np.arange(N) >> j) & 1) * 2 ** (j / 4) for j in range(m))
        self.rep, self.short = n > N, max(0, N - n)
        rev = np.array([int(bin(i)[2:].zfill(m)[::-1], 2) for i in range(N)])
        self.puncture = k / n <= 7 / 16
        cut = rev[:self.short] if self.puncture else rev[N - self.short:]            # bit-reversed: spread punctured / shortened outputs
        w = w.astype(float)
        if self.short:
            w[cut] = -1                                                              # the inputs that go with them carry nothing: frozen
        self.sent = np.setdiff1d(np.arange(N), cut)
        self.frozen = np.ones(N, np.uint8)
        self.frozen[np.argsort(w, kind="stable")[N - k:]] = 0
        self.name = f"polar N{N} L{L}"

    def encode(self, u):
        x = np.zeros(2 ** self.m, np.uint8)
        x[self.frozen == 0] = u
        for j in range(self.m):
            x = x.reshape(-1, 2, 1 << j)
            x[:, 0] ^= x[:, 1]
            x = x.ravel()
        return x[np.arange(self.n) % x.size] if self.rep else x[self.sent]

    def decode(self, L):
        N = 2 ** self.m
        l = np.zeros(N) if self.puncture else np.full(N, 1e3)
        if self.rep:
            l = np.zeros(N)
            np.add.at(l, np.arange(self.n) % N, L)
        else:
            l[self.sent] = L
        l, out = np.ascontiguousarray(l, np.float32), np.zeros(self.k, np.uint8)
        ok = lib().scl(_p(l), self.m, _p(self.frozen), self.k, self.crc, C.c_uint(CRCS.get(self.crc, 0)), self.L, _p(out))
        return out, bool(ok)


@functools.cache
def peg(n, m, dv=3, seed=1):
    """Progressive edge growth: variable degree dv, as few short cycles as it finds. -> checks of each variable."""
    r = np.random.default_rng(seed)
    vc, cv = [[] for _ in range(n)], [[] for _ in range(m)]
    for v in range(n):
        for e in range(dv):
            if e == 0:
                cand = np.arange(m)
            else:
                seen, front = np.zeros(m, bool), set(vc[v])
                seen[list(front)] = True
                vs = {v}
                last = ~seen
                while True:
                    nv = {b for c in front for b in cv[c]} - vs
                    vs |= nv
                    nc = {c for b in nv for c in vc[b] if not seen[c]}
                    if not nc:
                        break
                    seen[list(nc)] = True
                    if seen.all():
                        break
                    last, front = ~seen, nc
                cand = np.flatnonzero(last)
            d = np.array([len(cv[c]) for c in cand])
            c = int(r.choice(cand[d == d.min()]))
            vc[v].append(c)
            cv[c].append(v)
    return vc


class Ldpc:
    """Regular (3, d) PEG code, systematic after Gaussian elimination; sum-product by default."""
    def __init__(self, k, n, crc=16, it=60, minsum=False):
        self.k, self.n, self.crc, self.it, self.minsum = k, n, crc, it, minsum
        m = n - k
        vc = peg(n, m)
        H = np.zeros((m, n), np.uint8)
        for v, c in enumerate(vc):
            H[c, v] = 1
        self.cp = np.concatenate([[0], np.cumsum(H.sum(1))]).astype(np.int32)
        self.vi = np.nonzero(H)[1].astype(np.int32)
        A, piv, r = H.copy(), [], 0
        for c in range(n - 1, -1, -1):
            q = np.flatnonzero(A[r:, c])
            if not q.size:
                continue
            A[[r, r + q[0]]] = A[[r + q[0], r]]
            o = np.flatnonzero(A[:, c])
            A[o[o != r]] ^= A[r]
            piv.append(c)
            r += 1
            if r == m:
                break
        self.par, self.info = np.array(piv), np.setdiff1d(np.arange(n), piv)[:k]
        self.P = A[:r][:, self.info]
        self.name = f"LDPC (3,{n * 3 / m:.1f})"

    def encode(self, u):
        x = np.zeros(self.n, np.uint8)
        x[self.info] = u
        x[self.par] = self.P @ u.astype(int) & 1
        return x

    def decode(self, L):
        L, h = np.ascontiguousarray(L, np.float32), np.zeros(self.n, np.uint8)
        lib().ldpc(_p(L), self.n, self.n - self.k, _p(self.cp), _p(self.vi), self.it, int(self.minsum), _p(h))
        u = h[self.info]
        return u, not self.crc or crc_ok(u, self.crc)
