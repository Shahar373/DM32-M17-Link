# SPDX-License-Identifier: MIT
"""Coding blocks, batched over frames (numpy). Soft values are LLRs: positive means bit 0; 0 is an erasure (a punctured bit)."""
from __future__ import annotations

import functools

import numpy as np

K5 = (0x13, 0x1D)            # M17: G1 = 1 + D3 + D4, G2 = 1 + D + D2 + D4; most significant bit = the newest input
K7 = (0o171, 0o133)          # the common K = 7 rate 1/2 code
K7_3 = (0o171, 0o165, 0o133)
K7_4 = (0o171, 0o165, 0o133, 0o133)


def crc16(bits: np.ndarray) -> np.ndarray:
    """M17's CRC (0x5935, init 0xFFFF) over rows of bits. Returns (N, 16) bits. A row with its CRC appended gives zeros."""
    b = np.atleast_2d(bits).astype(np.uint32)
    r = np.full(b.shape[0], 0xFFFF, np.uint32)
    for i in range(b.shape[1]):
        top = (r >> 15) ^ b[:, i]
        r = ((r << 1) & 0xFFFF) ^ np.where(top & 1, 0x5935, 0).astype(np.uint32)
    return ((r[:, None] >> np.arange(15, -1, -1)) & 1).astype(np.uint8)


def conv(u: np.ndarray, gens=K5) -> np.ndarray:
    """(N, T) bits, tail included by the caller -> (N, T * n) coded bits."""
    u = np.atleast_2d(u).astype(np.uint8)
    k = max(g.bit_length() for g in gens)
    p = np.concatenate([np.zeros((u.shape[0], k - 1), np.uint8), u], 1)
    out = np.zeros((u.shape[0], u.shape[1], len(gens)), np.uint8)
    for j, g in enumerate(gens):
        for d in range(k):
            if g >> (k - 1 - d) & 1:
                out[:, :, j] ^= p[:, k - 1 - d:p.shape[1] - d]
    return out.reshape(u.shape[0], -1)


@functools.cache
def _trellis(gens):
    k = max(g.bit_length() for g in gens)
    s = 1 << (k - 1)
    # state = the last k-1 inputs, newest in the top bit; next state t comes from (t << 1 & mask) | x with input t >> (k-2)
    prev = np.zeros((s, 2), np.int64)
    sign = np.zeros((s, 2, len(gens)))
    for t in range(s):
        u = t >> (k - 2)
        for x in (0, 1):
            o = ((t << 1) & (s - 1)) | x
            reg = u << (k - 1) | o
            prev[t, x] = o
            sign[t, x] = [1 - 2 * (bin(reg & g).count("1") & 1) for g in gens]
    return k, s, prev, sign


def viterbi(llr: np.ndarray, gens=K5) -> np.ndarray:
    """(N, T * n) LLRs of a zero-tailed code -> (N, T) bits, tail included."""
    k, s, prev, sign = _trellis(gens)
    n = len(gens)
    L = np.atleast_2d(llr).astype(np.float32)
    N, T = L.shape[0], L.shape[1] // n
    L = L.reshape(N, T, n)
    m = np.full((N, s), -1e9, np.float32)
    m[:, 0] = 0
    dec = np.zeros((T, N, s), np.uint8)
    sg = sign.reshape(-1, n).T.astype(np.float32)
    for i in range(T):
        c = m[:, prev] + (L[:, i] @ sg).reshape(N, s, 2)
        d = c[:, :, 1] > c[:, :, 0]
        dec[i] = d
        m = np.where(d, c[:, :, 1], c[:, :, 0])
    st = np.zeros(N, np.int64)
    out = np.zeros((N, T), np.uint8)
    r = np.arange(N)
    for i in range(T - 1, -1, -1):
        out[:, i] = st >> (k - 2)
        st = ((st << 1) & (s - 1)) | dec[i, r, st]
    return out


@functools.cache
def punct(coded: int, keep: int) -> np.ndarray:
    """Evenly spread puncturing: a mask over `coded` positions that keeps `keep`."""
    i = np.arange(coded)
    m = (i * keep) // coded != ((i + 1) * keep) // coded
    assert m.sum() == keep
    return m


@functools.cache
def _golay_rows():
    r = np.zeros((12, 12), np.uint8)
    for i in range(12):
        v = 1 << (22 - i)
        rem = v
        for b in range(22, 10, -1):
            if rem >> b & 1:
                rem ^= 0xC75 << (b - 11)
        chk = (rem & 0x7FF) << 1
        chk |= (1 + bin(rem & 0x7FF).count("1")) & 1
        r[i] = [chk >> (11 - j) & 1 for j in range(12)]
    return r


def golay24(d: np.ndarray) -> np.ndarray:
    d = np.asarray(d, np.uint8).reshape(-1, 12)
    return np.concatenate([d, d @ _golay_rows() % 2], 1)


@functools.cache
def _book(kind):
    if kind == "golay":
        d = (np.arange(4096)[:, None] >> np.arange(11, -1, -1) & 1).astype(np.uint8)
        return d, golay24(d)
    if kind == "golay23":
        d, c = _book("golay")
        return d, c[:, :23]
    d = (np.arange(2048)[:, None] >> np.arange(10, -1, -1) & 1).astype(np.uint8)      # Hamming (15,11), TIA-102.BAAA check columns
    p = np.array([[1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0], [1, 1, 1, 1, 0, 0, 0, 1, 1, 1, 0], [1, 1, 0, 0, 1, 1, 0, 1, 1, 0, 1],
                  [1, 0, 1, 0, 1, 0, 1, 1, 0, 1, 1]], np.uint8)
    return d, np.concatenate([d, d @ p.T % 2], 1)


def block_decode(llr: np.ndarray, kind: str) -> tuple[np.ndarray, np.ndarray]:
    """Maximum likelihood soft decoding against the whole codebook. Returns (data bits, hard bits corrected)."""
    d, c = _book(kind)
    L = np.asarray(llr, np.float32).reshape(-1, c.shape[1])
    best = np.concatenate([np.argmax(L[i:i + 512] @ (1 - 2.0 * c.T).astype(np.float32), 1) for i in range(0, len(L), 512)])
    return d[best], ((L < 0) != c[best].astype(bool)).sum(1)


@functools.cache
def interleaver(n: int) -> np.ndarray:
    """M17's permutation for 368 bits; for other sizes a fixed pseudo-random one."""
    if n == 368:
        x = np.arange(368)
        return (45 * x + 92 * x * x) % 368
    return np.random.default_rng(n).permutation(n)


def scramble_seq(n: int) -> np.ndarray:
    """Whitening for the HD frames: x^9 + x^5 + 1, seed 0x1FF, so it differs from M17's table on purpose."""
    s, out = 0x1FF, np.zeros(n, np.uint8)
    for i in range(n):
        out[i] = s >> 8 & 1
        s = (s << 1 | ((s >> 8 ^ s >> 4) & 1)) & 0x1FF
    return out
