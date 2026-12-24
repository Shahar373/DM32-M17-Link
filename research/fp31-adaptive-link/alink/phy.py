# SPDX-License-Identifier: MIT
"""Frames through the radio's own soft modem and framer (native/probe.c), SIMULATION: symbols -> FM with noise, fading, offset -> the DM32's
8 kHz discriminator copy -> RadioFoundry's code -> units -> formats tried on each unit."""
from __future__ import annotations

import ctypes as C
import functools
import os

import numpy as np

from hdlab import fec, hdproto as H
from hdlab.pipe import tap
from hdlab.wave import Wave, add_noise, fading, modulate

from . import HERE
from .frames import FRAMES, SYMS, Robust, protected

OUT = HERE / "_work"
W = Wave("dm32", 4800, 4, 2400, "rrc", .2, osr=10)
FS, FRAME_S, LEAD_S = 48000, .040, .200
ID_HEADER, ID_VOICE, ID_STREAM = 8, 9, 0


class Fmt(C.Structure):
    _fields_ = [(n, C.c_int32) for n in ("info", "k", "ngen")] + [("gen", C.c_int32 * 4)] + \
        [(n, C.c_int32) for n in ("two", "coded", "limit", "crc", "sync_id", "npos")] + \
        [("pos", C.c_int32 * 1500), ("white", C.c_uint8 * 368), ("period", C.c_int32)]


REC = np.dtype([("t", "<u4"), ("sync", "<i4"), ("chosen", "<i4"), ("errs", "<i4"), ("open", "<i4"), ("bits", "u1", 40), ("soft", "i1", 192),
                ("all_errs", "<i4", 8), ("all_ok", "<i4", 8)])


@functools.cache
def lib():
    p = (__import__("pathlib").Path(os.environ["ALINK_OUT"]) if "ALINK_OUT" in os.environ else OUT) / "libprobe.so"
    if not p.exists():
        raise FileNotFoundError(f"{p}: run native/build.sh with a prepared firmware tree")
    x = C.CDLL(str(p))
    assert x.probe_sizes() == C.sizeof(Fmt) << 16 | REC.itemsize
    return x


def available():
    try:
        return bool(lib())
    except (FileNotFoundError, OSError):
        return False


# Channel bits off the path that a receiver still trusts. With a CRC-6 the count only backs it up (results/phy_limits)
LIMIT = {"c32k7": 70, "c16r4": 95, "c16x2": 34, "mbe24x2": 24, "mbe24r3": 80}


@functools.cache
def fmt(key):
    f = FRAMES[key]
    if isinstance(f, Robust):
        full, rep, m, il, wh = f._maps()
        kept = np.flatnonzero(m)
        pos = np.full(full * rep, -1)
        pos[kept] = il
        gens, info, two, limit, crc, sync = f.gens, f.info, f.two, LIMIT[key], 1, ID_VOICE
    elif key == "std":
        s, wh = f.scheme, fec.scramble_seq(368)
        pos = np.full(296, -1)
        pos[np.flatnonzero(s.P2)] = fec.interleaver(368)[96:]
        gens, info, two, limit, crc, sync, full = fec.K5, 148, False, f.limit, 0, ID_STREAM, 296
    else:
        s, wh = f.scheme, fec.scramble_seq(368)
        n = 2 * s.unc_each
        m = fec.punct(s.info * len(s.gens), 368 - n)
        pos = np.full(m.size, -1)
        pos[np.flatnonzero(m)] = fec.interleaver(368)[:368 - n]
        gens, info, two, limit, crc, sync, full = s.gens, s.info, False, f.limit, 0, ID_VOICE, m.size
    k = max(g.bit_length() for g in gens)
    x = Fmt(info=info, k=k, ngen=len(gens), two=two, coded=int((pos >= 0).sum()), limit=limit, crc=crc, sync_id=sync, npos=pos.size, period=full)
    x.gen[:len(gens)] = gens
    x.pos[:pos.size] = [int(i) for i in pos]
    x.white[:wh.size] = [int(i) for i in wh]
    return x


def info_bits(key, voice, sig):
    """What the prober reports for a sent frame, without CRC and tail: (bits, how many)."""
    f = FRAMES[key]
    if key == "std":
        return np.concatenate([np.zeros((len(voice), 16), np.uint8), voice], 1)
    if isinstance(f, Robust):
        return np.concatenate([sig, voice], 1)
    o, n = f.scheme._order(), 2 * f.scheme.unc_each
    return np.concatenate([sig, voice[:, o][:, :f.voice - n]], 1)


def sync(key):
    s = H.sync_symbols("voice")
    if key == "std":
        w = H.M17_SYNC["stream"]
        s = np.array([H.MAP4[w >> (14 - 2 * i) & 3] for i in range(8)])
    return s


def frames_symbols(key, voice, sig):
    x = FRAMES[key].encode(voice, sig)
    return np.concatenate([np.tile(sync(key), (len(x), 1)), x], 1).ravel()


def signal(sym, cn0, rng, cfo=0., ppm=0., doppler=0., gain=None, lead=LEAD_S, tail=.08, interferer=None):
    """Symbols -> the DM32's samples; the signal starts at `lead` seconds. cn0 in dB-Hz of the mean carrier. gain: amplitude per sample."""
    z = modulate(sym, W)
    if ppm:
        n = int(z.size / (1 + ppm * 1e-6))
        t = np.arange(n) * (1 + ppm * 1e-6)
        z = np.interp(t, np.arange(z.size), z.real) + 1j * np.interp(t, np.arange(z.size), z.imag)
    if doppler:
        z = z * fading(z.size, FS, doppler, rng)
    z = np.concatenate([np.zeros(int(lead * FS)), z, np.zeros(int(tail * FS))])
    if gain is not None:
        z = z * gain[:z.size]
    if interferer is not None:
        z = z + interferer[:z.size]
    z = add_noise(z * np.exp(2j * np.pi * cfo * np.arange(z.size) / FS), FS, cn0, rng)
    return tap(z, phase=rng.uniform())


def run(x, keys, lost=5, sticky=0, grid=0):
    """grid: probe clock (us) of a frame start; then a call opens only there. A genie, for formats one unit cannot confirm.
    -> (records, times an open call was dropped)."""
    f = (Fmt * len(keys))(*[fmt(k) for k in keys])
    x = np.ascontiguousarray(x, np.int16)
    out, n = np.zeros(x.size // 200 + 50, REC), C.c_int()
    k = lib().probe_run(f, len(keys), lost, sticky, C.c_uint32(grid), x.ctypes.data_as(C.c_void_p), x.size, out.ctypes.data_as(C.c_void_p), out.size, C.byref(n))
    assert k >= 0
    return out[:k], n.value


def call(key, n, rng, header=True):
    """A transmission of n random voice frames: symbols, the frames' information bits, where the first voice frame starts (s)."""
    f = FRAMES[key]
    v, g = rng.integers(0, 2, (n, f.voice)).astype(np.uint8), rng.integers(0, 2, (n, f.sig)).astype(np.uint8)
    if key != "std":
        g[:, :4] = [H.ibits(i % H.RECORD_FRAMES, 4) for i in range(n)]
    pre = np.tile([3., -3.], 96)
    if key == "std":
        w = H.M17_SYNC["lsf"]
        hd = np.concatenate([[H.MAP4[w >> (14 - 2 * i) & 3] for i in range(8)], H.MAP4[rng.integers(0, 4, SYMS)]])
    else:
        hd = H.header_symbols(H.Header(5, 6, H.KIND_VOICE, 1, 7))
    s = np.concatenate([pre, hd if header else [], frames_symbols(key, v, g), np.tile(H.sync_symbols("eot"), 24)])
    return s, info_bits(key, v, g), (192 + (hd.size if header else 0)) / 4800


def match(rec, key, idx, info, start, lead=LEAD_S):
    """Units -> per sent frame: 0 no unit there, 1 unit but no format accepted, 2 accepted and right, 3 accepted by this format but wrong,
    4 accepted as another format."""
    state = np.zeros(len(info), int)
    n = info.shape[1]
    got = np.unpackbits(rec["bits"], axis=1)[:, :n]
    prot = np.arange(n) if key != "std" else np.arange(16, n)
    for i, r in enumerate(rec):
        t = (r["t"] / 1e6 - 1.0 - lead - start - delay()) / FRAME_S
        j = round(t)
        if 0 <= j < len(info) and abs(t - j) < .1:
            state[j] = 1 if r["chosen"] < 0 else 4 if r["chosen"] != idx else 2 if (got[i, prot] == info[j, prot]).all() else 3
    return state


@functools.cache
def delay():
    """The receive chain's fixed delay in the simulated clock."""
    r = np.random.default_rng(0)
    s, info, start = call("hd", 30, r)
    rec, _ = run(signal(s, 70, r), ["hd"])
    got = np.unpackbits(rec["bits"], axis=1)[:, :info.shape[1]]
    d = [x["t"] / 1e6 - 1.0 - LEAD_S - start - FRAME_S * j for x, b in zip(rec, got) for j in np.flatnonzero((info == b).all(1))]
    assert len(d) > 25
    return float(np.median(d))
