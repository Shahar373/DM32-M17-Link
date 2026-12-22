# SPDX-License-Identifier: MIT
"""M17Link HD wire format, EXPERIMENTAL version 1: frames <-> channel symbols. Not M17: other sync words, other whitening, other header.

Frame: 8 sync symbols + 184 symbols (368 bits), 40 ms at 4800 symbols/s. One convolutional code everywhere (K = 7, 171/133 octal).
See HD_LIVE_PROTOCOL.md and HD_DATA_PROTOCOL.md."""
from __future__ import annotations

import dataclasses

import numpy as np

from . import fec
from .voiceframe import SCHEMES
from .wave import MAP4

VERSION = 1
# Eight outer symbols each: >= 3 symbols from every M17 sync word and from both preamble phases, >= 3 from each other, and no extra locks of
# the repository's M17 receiver against random 4FSK (bench/coexist.py; the first voice word, 0xDD7F, was M17's packet sync shifted by one symbol)
SYNC = {"header": 0x57DF, "voice": 0xF7F5, "data": 0xDFF7, "eot": 0x7D55}
M17_SYNC = {"lsf": 0x55F7, "stream": 0xFF5D, "packet": 0x75FF, "bert": 0xDF55, "eot": 0x555D}
KIND_VOICE, KIND_DATA, KIND_ACK, KIND_CONTROL = range(4)
CODEC = {1: "imbe_uep_k7", 2: "amr475_uep_k7", 3: "mbe2400_k7r4"}       # numbers used on air -> framing scheme
MCS = {1: 18, 2: 26, 3: 34}                                             # payload bytes per data frame
F_LAST_BLOCK, F_ACK_REQ, F_FINAL = 1, 2, 4
PAY, IL, WH = 368, fec.interleaver(368), fec.scramble_seq(368)
RECORD_FRAMES, POS_LAST = 10, 15
WINDOW = 88
SLOT = 144                                                               # the DM32's transmitter takes 144 symbols per 30 ms


def sync_symbols(name):
    w = SYNC[name]
    return np.array([MAP4[w >> (14 - 2 * i) & 3] for i in range(8)])


def ibits(v: int, n: int) -> np.ndarray:
    return np.array([v >> (n - 1 - i) & 1 for i in range(n)], np.uint8)


def bint(b) -> int:
    v = 0
    for x in b:
        v = v << 1 | int(x)
    return v


def to_symbols(b):
    b = np.asarray(b, np.int64).ravel()
    return MAP4[b[0::2] * 2 + b[1::2]]


def seal(info, mask=0):
    return np.concatenate([info, fec.crc16(info)[0] ^ ibits(mask, 16)]).astype(np.uint8)


def check(b, mask=0) -> bool:
    return not (fec.crc16(b[:-16])[0] ^ ibits(mask, 16) ^ b[-16:]).any()


def code(info) -> np.ndarray:
    """Information bits + 6 tail bits, K = 7, punctured to 368, interleaved, whitened."""
    c = fec.conv(np.concatenate([info, np.zeros(6, np.uint8)])[None], fec.K7)[0]
    x = np.empty(PAY, np.uint8)
    x[IL] = c[fec.punct(c.size, PAY)]
    return x ^ WH


def decode(L, n) -> np.ndarray:
    """368 LLRs -> n information bits."""
    m = fec.punct(2 * (n + 6), PAY)
    full = np.zeros(m.size, np.float32)
    full[m] = (np.asarray(L) * (1 - 2.0 * WH))[IL]
    return fec.viterbi(full, fec.K7)[0, :n]


@dataclasses.dataclass(frozen=True)
class Header:
    """224 bits + CRC-16. meta: 96 bits, by kind (HD_DATA_PROTOCOL.md section 3)."""
    dst: int
    src: int
    kind: int
    codec: int                              # voice: codec number; data: MCS; ack: the block's MCS; control: operation
    session: int
    flags: int = 0
    meta: bytes = bytes(12)
    version: int = VERSION

    def info(self):
        return seal(np.concatenate([ibits(self.dst, 48), ibits(self.src, 48), ibits(self.version, 4), ibits(self.kind, 4), ibits(self.codec, 4),
                                    ibits(self.flags, 4), ibits(self.session, 16), np.unpackbits(np.frombuffer(self.meta, np.uint8))]))

    @classmethod
    def parse(cls, b):
        if b.size != 240 or not check(b):
            return None
        return cls(bint(b[:48]), bint(b[48:96]), bint(b[100:104]), bint(b[104:108]), bint(b[112:128]), bint(b[108:112]), np.packbits(b[128:224]).tobytes(),
                   bint(b[96:100]))


def header_symbols(h):
    """The header frame, sent twice: a receiver adds the soft values of both, which makes it as robust as MCS 1."""
    return np.tile(np.concatenate([sync_symbols("header"), to_symbols(code(h.info()))]), 2)


def record(dst, src, codec):
    """The late-entry record: 120 bits, sent 12 at a time over ten voice frames."""
    return seal(np.concatenate([ibits(dst, 48), ibits(src, 48), ibits(VERSION, 4), ibits(codec, 4)]))


def parse_record(b):
    return None if not check(b) else {"dst": bint(b[:48]), "src": bint(b[48:96]), "version": bint(b[96:100]), "codec": bint(b[100:104])}


def voice_symbols(codec, pair_bits, sig):
    return np.concatenate([sync_symbols("voice"), to_symbols(SCHEMES[CODEC[codec]].encode(pair_bits, sig))])


def data_info_bits(mcs):
    return 16 + 8 * MCS[mcs] + (2 if mcs == 1 else 0) + 16          # MCS 1 has two reserved zero bits, so that the code fills the frame


def data_symbols(mcs, session, block, index, payload: bytes):
    """One data frame: block number, frame index, payload; the CRC is masked with the session so another transfer's frame never passes."""
    p = payload.ljust(MCS[mcs], b"\0")
    i = np.concatenate([ibits(block & 255, 8), ibits(index, 8), np.unpackbits(np.frombuffer(p, np.uint8)), np.zeros(2 if mcs == 1 else 0, np.uint8)])
    return np.concatenate([sync_symbols("data"), to_symbols(code(seal(i, session)))])


def parse_data(L, mcs, session):
    b = decode(L, data_info_bits(mcs))
    return (bint(b[:8]), bint(b[8:16]), np.packbits(b[16:16 + 8 * MCS[mcs]]).tobytes()) if check(b, session) else None


def burst(frames) -> np.ndarray:
    """40 ms preamble (as M17: a carrier detector sees a known pattern), the frames, 6 end words, padded to the transmitter's 30 ms slot."""
    x = np.concatenate([np.tile([3.0, -3.0], 96), *frames, np.tile(sync_symbols("eot"), 6)])
    return np.concatenate([x, np.tile(sync_symbols("eot"), 18)[:-x.size % SLOT]])


def voice_burst(dst, src, codec, pairs, session=0):
    """pairs: (N, voice bits). Header, then the frames; the last frame carries POS 15 and the frame count."""
    rec, f = record(dst, src, codec), [header_symbols(Header(dst, src, KIND_VOICE, codec, session))]
    for i, p in enumerate(pairs):
        pos = i % RECORD_FRAMES
        sig = np.concatenate([ibits(pos, 4), rec[12 * pos:12 * pos + 12]]) if i < len(pairs) - 1 else np.concatenate([ibits(POS_LAST, 4), ibits(len(pairs) & 4095, 12)])
        f.append(voice_symbols(codec, p, sig))
    return burst(f)


def data_burst(dst, src, session, mcs, block, frames: dict, total, flags, crc32):
    """One block (<= WINDOW frames) or the missing part of it. meta: block 8, frames in block 8, total bytes 32, CRC-32 of the object 32, sent 8, 0."""
    meta = bytes([block & 255, total["block_frames"], *total["bytes"].to_bytes(4, "big"), *crc32.to_bytes(4, "big"), len(frames), 0])
    h = header_symbols(Header(dst, src, KIND_DATA, mcs, session, flags, meta))
    return burst([h] + [data_symbols(mcs, session, block, i, p) for i, p in sorted(frames.items())])


A_COMPLETE, A_NOT_SEEN, A_REFUSED = 1, 2, 4                               # ACK flags


def ack_burst(dst, src, session, mcs, block, got: set, flags=0, value=0):
    """got: the bitmap. With `complete` the 88 bits hold the object's CRC-32 instead, with `not seen` the receiver's memory in seconds."""
    body = (value.to_bytes(4, "big") + bytes(7)) if flags & (A_COMPLETE | A_NOT_SEEN) else sum(1 << (WINDOW - 1 - i) for i in got).to_bytes(11, "big")
    return burst([header_symbols(Header(dst, src, KIND_ACK, mcs, session, flags, bytes([block & 255]) + body))])


def control_burst(dst, src, session, op, meta=bytes(12), flags=0):
    return burst([header_symbols(Header(dst, src, KIND_CONTROL, op, session, flags, meta))])


def ack_set(h):
    """(block, frames received) of an answer without the complete or not-seen flag."""
    v = int.from_bytes(h.meta[1:], "big")
    return h.meta[0], {i for i in range(WINDOW) if v >> (WINDOW - 1 - i) & 1}
