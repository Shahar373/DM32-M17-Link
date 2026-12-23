# SPDX-License-Identifier: MIT
"""HD wire format version 1, the data part: messages <-> coded 46-byte air frames.

Written independently of research/m17link-hd-voice-data/hdlab (the reference); tests/hddata/test_wire.py checks that both give the same
symbols and that vectors/hd_v1.json holds. Soft values are LLRs: positive means bit 0, 0 is an erasure.

One frame on air is 8 sync symbols + 368 coded bits, 40 ms. `AirFrame` is what crosses the raw host interface."""
from __future__ import annotations

import functools
from dataclasses import dataclass, field, replace

import numpy as np

VERSION = 1
KIND_VOICE, KIND_DATA, KIND_ACK, KIND_CONTROL = range(4)
SYNC = {"header": 0x57DF, "voice": 0xF7F5, "data": 0xDFF7, "eot": 0x7D55}
S_HEADER, S_DATA = 1, 2                                 # frame kinds on the raw interface
MCS = {1: 18, 2: 26, 3: 34}                             # payload bytes per data frame
WINDOW, MAX_BLOCKS = 88, 256
F_ACK_REQ = 2                                           # header flag of a data burst
COMPLETE, NOT_SEEN, REFUSED = 1, 2, 4                   # header flags of an answer
QUERY, CANCEL, CAPS = 1, 2, 3                           # control operations
R_NONE, R_TOO_LARGE, R_BUSY, R_DAMAGED, R_NOT_ACCEPTED = range(5)
REASONS = {R_NONE: "refused", R_TOO_LARGE: "too_large", R_BUSY: "receiver_busy", R_DAMAGED: "object_check_failed", R_NOT_ACCEPTED: "not_accepted"}
CODED_BITS, CODED_BYTES = 368, 46
FRAME_S, SLOT_SYMBOLS, SYMBOL_RATE = .04, 144, 4800
ADDR_BITS = 48


# ---- coding -----------------------------------------------------------------------------------------------------------
def crc16(v: int, n: int) -> int:
    """M17's CRC (polynomial 0x5935, start 0xFFFF) over the n lowest bits of v, highest first."""
    r = 0xFFFF
    for i in range(n - 1, -1, -1):
        top = r >> 15 ^ v >> i & 1
        r = r << 1 & 0xFFFF
        if top:
            r ^= 0x5935
    return r


@functools.cache
def _maps(n_info):
    """For a frame of n_info information bits: which coded bit goes to which place on air, and the whitening."""
    coded = 2 * (n_info + 6)
    keep = [i for i in range(coded) if i * CODED_BITS // coded != (i + 1) * CODED_BITS // coded]
    il = [(45 * x + 92 * x * x) % CODED_BITS for x in range(CODED_BITS)]
    return coded, np.array(keep), np.array(il)


def _whitening():
    s, out = 0x1FF, []
    for _ in range(CODED_BITS):
        out.append(s >> 8)
        s = (s << 1 | (s >> 8 ^ s >> 4) & 1) & 0x1FF
    return np.array(out, np.uint8)


WHITE = _whitening()
G = (0o171, 0o133)
_DELAYS = [[d for d in range(7) if g >> (6 - d) & 1] for g in G]


def _bits(v: int, n: int) -> np.ndarray:
    pad = -n % 8
    return np.unpackbits(np.frombuffer((v << pad).to_bytes((n + pad) // 8, "big"), np.uint8))[:n]


def _int(bits) -> int:
    n = len(bits)
    return int.from_bytes(np.packbits(bits).tobytes(), "big") >> (-n % 8)


def code(info: int, n: int) -> bytes:
    """n information bits (CRC included) -> 46 coded bytes: K = 7 convolution, puncturing, interleaving, whitening."""
    coded, keep, il = _maps(n)
    u, t = info << 6, n + 6                             # six tail bits
    c = np.empty(coded, np.uint8)
    for j, ds in enumerate(_DELAYS):
        x = 0
        for d in ds:
            x ^= u >> d
        c[j::2] = _bits(x, t)
    air = np.empty(CODED_BITS, np.uint8)
    air[il] = c[keep]
    return np.packbits(air ^ WHITE).tobytes()


@functools.cache
def _trellis():
    prev, idx = np.zeros((64, 2), np.int64), np.zeros((64, 2), np.int64)
    for t in range(64):
        for x in (0, 1):
            o = (t << 1 & 63) | x
            reg = (t >> 5) << 6 | o
            prev[t, x] = o
            idx[t, x] = sum((bin(reg & g).count("1") & 1) << (1 - j) for j, g in enumerate(G))
    return prev, idx


def decode(llr: np.ndarray, n: int) -> list[int]:
    """(N, 368) soft values -> N integers of n information bits. The CRC is not checked here."""
    coded, keep, il = _maps(n)
    L = np.atleast_2d(np.asarray(llr, np.float32)) * (1 - 2.0 * WHITE).astype(np.float32)
    N, T = len(L), n + 6
    full = np.zeros((N, coded), np.float32)
    full[:, keep] = L[:, il]
    a, b = full[:, 0::2], full[:, 1::2]
    bm = np.stack([a + b, a - b, b - a, -a - b], 2)     # branch metrics for output pairs 00, 01, 10, 11
    prev, idx = _trellis()
    m = np.full((N, 64), -1e9, np.float32)
    m[:, 0] = 0
    dec = np.empty((T, N, 64), bool)
    for i in range(T):
        c = m[:, prev] + bm[:, i][:, idx]
        d = c[:, :, 1] > c[:, :, 0]
        dec[i] = d
        m = np.where(d, c[:, :, 1], c[:, :, 0])
    st, r, out = np.zeros(N, np.int64), np.arange(N), np.empty((N, T), np.uint8)
    for i in range(T - 1, -1, -1):
        out[:, i] = st >> 5
        st = (st << 1 & 63) | dec[i, r, st]
    return [_int(x[:n]) for x in out]


def hard_llr(frame: bytes) -> np.ndarray:
    return 1.0 - 2.0 * np.unpackbits(np.frombuffer(frame, np.uint8)).astype(np.float32)


# ---- messages --------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Data:
    src: int
    dst: int
    session: int
    mcs: int
    block: int
    block_frames: int
    size: int
    crc: int
    frames: dict = field(default_factory=dict)          # index -> payload; after reception only those that passed their CRC


@dataclass(frozen=True)
class Ack:
    src: int
    dst: int
    session: int
    mcs: int
    block: int
    flags: int = 0
    got: frozenset = frozenset()
    crc: int = 0                                        # with COMPLETE
    memory_s: int = 0                                   # with NOT_SEEN
    reason: int = 0                                     # with REFUSED


@dataclass(frozen=True)
class Control:
    src: int
    dst: int
    session: int
    op: int
    block: int = 0
    crc: int = 0


@dataclass(frozen=True)
class AirFrame:
    kind: int                                           # S_HEADER or S_DATA
    coded: bytes


HEADER_BITS = 240


def _header(dst, src, kind, codec, flags, session, meta: bytes) -> list[AirFrame]:
    if not (0 < dst < 1 << 48 and 0 < src < 1 << 48 and 0 <= session < 1 << 16 and len(meta) == 12):
        raise ValueError("header field out of range")
    v = dst << 176 | src << 128 | VERSION << 124 | kind << 120 | codec << 116 | flags << 112 | session << 96 | int.from_bytes(meta, "big")
    f = AirFrame(S_HEADER, code(v << 16 | crc16(v, 224), HEADER_BITS))
    return [f, f]                                       # always twice: the receiver adds the soft values


def data_bits(mcs):
    return 32 + 8 * MCS[mcs] + (2 if mcs == 1 else 0)


def _data_frame(m: Data, i: int, p: bytes) -> AirFrame:
    n = data_bits(m.mcs)
    k, pad = MCS[m.mcs], 2 if m.mcs == 1 else 0
    if not 0 <= i < WINDOW or not len(p) <= k:
        raise ValueError("frame index or payload size")
    v = (m.block << 8 | i) << (8 * k + pad) | int.from_bytes(p.ljust(k, b"\0"), "big") << pad
    return AirFrame(S_DATA, code(v << 16 | crc16(v, n - 16) ^ m.session, n))


def encode(m) -> list[AirFrame]:
    """A message -> the frames of one burst, without preamble and end words (the modem adds those)."""
    if isinstance(m, Data):
        meta = bytes([m.block, m.block_frames, *m.size.to_bytes(4, "big"), *m.crc.to_bytes(4, "big"), len(m.frames), 0])
        return _header(m.dst, m.src, KIND_DATA, m.mcs, F_ACK_REQ, m.session, meta) + [_data_frame(m, i, p) for i, p in sorted(m.frames.items())]
    if isinstance(m, Control):
        return _header(m.dst, m.src, KIND_CONTROL, m.op, 0, m.session, bytes([m.block]) + bytes(7) + m.crc.to_bytes(4, "big"))
    if m.flags & COMPLETE:
        body = m.crc.to_bytes(4, "big") + bytes(7)
    elif m.flags & NOT_SEEN:
        body = min(max(int(m.memory_s), 0), 0xFFFFFFFF).to_bytes(4, "big") + bytes(7)
    elif m.flags & REFUSED:
        body = bytes([m.reason]) + bytes(10)            # version 1 leaves this field open; an older reader ignores it
    else:
        body = sum(1 << (WINDOW - 1 - i) for i in m.got).to_bytes(11, "big")
    return _header(m.dst, m.src, KIND_ACK, m.mcs, m.flags, m.session, bytes([m.block]) + body)


def _parse_header(v: int):
    if v & 0xFFFF != crc16(v >> 16, 224):
        return None
    v >>= 16
    f = {"dst": v >> 176, "src": v >> 128 & (1 << 48) - 1, "version": v >> 124 & 15, "kind": v >> 120 & 15, "codec": v >> 116 & 15,
         "flags": v >> 112 & 15, "session": v >> 96 & 0xFFFF, "meta": (v & (1 << 96) - 1).to_bytes(12, "big")}
    return f if f["version"] == VERSION else None


def decode_burst(frames, me: int | None = None):
    """[(kind, 368 soft values)] of one burst in time order -> Data, Ack, Control or None.

    None: no valid header, another version, a voice call, or not for `me`. Data is decoded only after its header: nothing can be checked
    without the session number."""
    heads, k = [], 0
    while k < len(frames) and frames[k][0] == S_HEADER and k < 2:
        heads.append(np.asarray(frames[k][1], np.float32))
        k += 1
    if not heads:
        return None
    tries = ([heads[0] + heads[1]] if len(heads) == 2 else []) + heads
    h = next((x for x in map(_parse_header, decode(np.array(tries), HEADER_BITS)) if x), None)
    if h is None or (me is not None and h["dst"] != me):
        return None
    m, a = h["meta"], (h["src"], h["dst"], h["session"])
    if h["kind"] == KIND_CONTROL:
        return Control(*a, h["codec"], m[0], int.from_bytes(m[8:12], "big"))
    if h["kind"] == KIND_ACK:
        v, fl = int.from_bytes(m[1:5], "big"), h["flags"]
        got = frozenset() if fl else frozenset(i for i in range(WINDOW) if m[1 + i // 8] >> (7 - i % 8) & 1)
        return Ack(*a, h["codec"], m[0], fl, got, v if fl & COMPLETE else 0, v if fl & NOT_SEEN else 0, m[1] if fl & REFUSED else 0)
    if h["kind"] != KIND_DATA or h["codec"] not in MCS:
        return None
    mcs, block, n = h["codec"], m[0], data_bits(h["codec"])
    d = Data(*a, mcs, block, m[1], int.from_bytes(m[2:6], "big"), int.from_bytes(m[6:10], "big"))
    if not consistent(d):
        return None
    soft = [np.asarray(x, np.float32) for kind, x in frames[k:] if kind == S_DATA]
    got, size, pad = {}, MCS[mcs], 2 if mcs == 1 else 0
    for v in decode(np.array(soft), n) if soft else ():
        if v & 0xFFFF != crc16(v >> 16, n - 16) ^ h["session"]:
            continue
        v >>= 16
        p = (v >> pad & (1 << 8 * size) - 1).to_bytes(size, "big")
        b, i = v >> (8 * size + pad + 8), v >> (8 * size + pad) & 255
        if b == block and i < d.block_frames:
            got[i] = p[:d.size - (block * WINDOW + i) * size]        # the last frame's padding is cut by the object's length
    return replace(d, frames=got)


def frame_count(size: int, mcs: int) -> int:
    return -(-size // MCS[mcs])


def consistent(d: Data) -> bool:
    """The header's block numbers must follow from the object's size: a receiver allocates nothing for a header that contradicts itself."""
    total = frame_count(d.size, d.mcs)
    return d.size > 0 and total <= WINDOW * MAX_BLOCKS and d.block * WINDOW < total and d.block_frames == min(WINDOW, total - d.block * WINDOW)


# ---- on air ---------------------------------------------------------------------------------------------------------
def air_s(n_frames: int) -> float:
    """Seconds on air of a burst of n frames (both headers included): preamble 192, frames, end words 48 symbols, padded to 30 ms slots."""
    return -(-(192 + 192 * n_frames + 48) // SLOT_SYMBOLS) * SLOT_SYMBOLS / SYMBOL_RATE


_MAP4 = np.array([1.0, 3.0, -1.0, -3.0])


def symbols(frames: list[AirFrame]) -> np.ndarray:
    """What the modem would send for a burst. For tests and offline IQ only: no code here writes to a radio."""
    def dib(b):
        x = np.unpackbits(np.frombuffer(b, np.uint8))
        return _MAP4[x[0::2] * 2 + x[1::2]]
    sync = {k: dib(v.to_bytes(2, "big")) for k, v in SYNC.items()}
    x = np.concatenate([np.tile([3.0, -3.0], 96)] + [np.concatenate([sync["header" if f.kind == S_HEADER else "data"], dib(f.coded)]) for f in frames]
                       + [np.tile(sync["eot"], 6)])
    return np.concatenate([x, np.tile(sync["eot"], 18)[:-x.size % SLOT_SYMBOLS]])
