# SPDX-License-Identifier: MIT
"""Interleaving over D frames for the robust formats: bit i of a code word goes out in frame b + (i mod D). No bit is added; the receiver
hears each word (D - 1) x 40 ms later and needs D frames of soft values.

One such frame cannot be decoded, so it cannot confirm a sync either. Here the simulation tells the receiver when a call may open (a genie);
following it is the real code. The results are therefore a little kind to interleaving."""
from __future__ import annotations

import numpy as np

from . import phy as P
from .frames import FRAMES, bits_to_levels, levels_to_llr


def spread(bits, D):
    """(N, coded) code words -> (N + D - 1, coded) frames; places no word fills carry zeros."""
    n, m = bits.shape
    out, i = np.zeros((n + D - 1, m), np.uint8), np.arange(m)
    for b in range(n):
        out[b + i % D, i] = bits[b]
    return out


def collect(L, D):
    """(N + D - 1, coded) soft frames, zeros where none came -> (N, coded)."""
    i = np.arange(L.shape[1])
    return np.stack([L[b + i % D, i] for b in range(len(L) - D + 1)])


def diag_call(key, n, D, rng):
    f = FRAMES[key]
    v, g = rng.integers(0, 2, (n, f.voice)).astype(np.uint8), rng.integers(0, 2, (n, f.sig)).astype(np.uint8)
    x = bits_to_levels(spread(f.bits(v, g), D), f.two)
    from hdlab import hdproto as H
    hd = H.header_symbols(H.Header(5, 6, H.KIND_VOICE, 1, 7))
    s = np.concatenate([np.tile([3., -3.], 96), hd, np.concatenate([np.tile(P.sync(key), (len(x), 1)), x], 1).ravel(), np.tile(H.sync_symbols("eot"), 24)])
    return s, v, (192 + hd.size) / 4800


def soft_frames(rec, two, n, start):
    """Units on the call's frame grid as normalised soft bits. The level comes from each unit's own symbols."""
    L = np.zeros((n, 184 if two else 368))
    for r in rec:
        t = (r["t"] / 1e6 - 1.0 - P.LEAD_S - start - P.delay()) / P.FRAME_S
        j = round(t)
        if 0 <= j < n and abs(t - j) < .1:
            y = r["soft"].astype(float)
            s = P.sync("hd")
            g, o = np.linalg.lstsq(np.stack([s, np.ones(8)], 1), y[:8], rcond=None)[0]
            if two:                      # half the symbols are up, half down: their means give level and offset
                hi, lo = y[y > np.median(y)].mean(), y[y <= np.median(y)].mean()
                g, o = (hi - lo) / 6, (hi + lo) / 2
            # a faded frame is noise after the discriminator: weigh it by how well it keeps to its level
            e = np.mean((np.abs(y[8:] - o) / max(g, 1) - 3) ** 2) if two else 0
            L[j] = levels_to_llr((y[8:] - o)[None] / max(g, 1), two)[0] / (1 + e)
    return L


def diag_decode(key, D, x, v, start, lost, sticky):
    f = FRAMES[key]
    old = P.fmt(key)
    keep = old.limit, old.crc
    old.limit, old.crc = 10 ** 6, 0      # one unit alone is not decodable: follow on syncs and on the clock
    try:
        rec, _ = P.run(x, [key], lost, sticky, int(1e6 * (1 + P.LEAD_S + start + P.delay())))
    finally:
        old.limit, old.crc = keep
    v2, _, _, ok = f.decode_llr(collect(soft_frames(rec, f.two, len(v) + D - 1, start), D))
    return ok & (v2 == v).all(1)
