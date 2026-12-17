# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""An independent M17 physical-layer reference encoder, written from the M17 specification (v2.0.x, the
"M17 Protocol Specification", sections Physical Layer and Data Link Layer), not from the M17Link C core.

Purpose: a second implementation to compare against the C core bit by bit, so an error shared by the core's own
encoder and decoder (which are tested against each other) cannot hide. It is slow pure Python + numpy and used only
in tests and the ``compat-check`` command; nothing in the receive or transmit path uses it.

Provenance of every constant is given next to it. Where the specification text leaves a convention open (the
direction of the interleaver permutation and the position of the Golay parity bits), the convention was chosen from
the specification's wording and then *confirmed* against the core; that is recorded in
sdr/docs/M17_COMPATIBILITY_MATRIX.md and is the only point where this module is not fully independent.
"""
from __future__ import annotations

import numpy as np

# --- constants (M17 spec) -------------------------------------------------------------------------------------------
SYMBOL_RATE = 4800                               # symbols/s
DEV_PER_SYMBOL_HZ = 800.0                        # +3 -> +2400 Hz, +1 -> +800 Hz
RRC_ALPHA = 0.5
SYNC_LSF, SYNC_STREAM, SYNC_PACKET, SYNC_BERT, EOT = 0x55F7, 0xFF5D, 0x75FF, 0xDF55, 0x555D
CRC_POLY, CRC_INIT = 0x5935, 0xFFFF
GOLAY_POLY = 0xC75                               # x^11+x^10+x^6+x^5+x^4+x^2+1 (Golay (23,12)), + overall parity
CONV_G1, CONV_G2 = 0b11001, 0b10111              # 1+D^3+D^4, 1+D+D^2+D^4 (K = 5)
P1 = [1] + [1, 0, 1, 1] * 15                     # LSF: 61 entries, 46 ones
P2 = [1] * 11 + [0]                              # stream: 12 entries, 11 ones
P3 = [1] * 7 + [0]                               # packet: 8 entries, 7 ones
QPP_F1, QPP_F2, FRAME_PAYLOAD_BITS = 45, 92, 368
RAND_SEQ = bytes([
    0xD6, 0xB5, 0xE2, 0x30, 0x82, 0xFF, 0x84, 0x62, 0xBA, 0x4E, 0x96, 0x90, 0xD8, 0x98, 0xDD, 0x5D,
    0x0C, 0xC8, 0x52, 0x43, 0x91, 0x1D, 0xF8, 0x6E, 0x68, 0x2F, 0x35, 0xDA, 0x14, 0xEA, 0xCD, 0x76,
    0x19, 0x8D, 0xD5, 0x80, 0xD1, 0x33, 0x87, 0x13, 0x57, 0x18, 0x2D, 0x29, 0x78, 0xC3])
DIBIT_TO_SYMBOL = {0b01: +3, 0b00: +1, 0b10: -1, 0b11: -3}
CALLSIGN_ALPHABET = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."
# Published CRC check values (spec, CRC section)
CRC_VECTORS = [(b"", 0xFFFF), (b"A", 0x206E), (b"123456789", 0x772B), (bytes(range(256)), 0x1C31)]


def bits(data: bytes, n: int | None = None) -> np.ndarray:
    b = np.unpackbits(np.frombuffer(bytes(data), np.uint8))
    return b if n is None else b[:n]


def crc16(data: bytes) -> int:
    c = CRC_INIT
    for byte in data:
        c ^= byte << 8
        for _ in range(8):
            c = ((c << 1) ^ CRC_POLY) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def callsign_encode(cs: str) -> int:
    v = 0
    for ch in reversed(cs.upper()):
        v = v * 40 + CALLSIGN_ALPHABET.index(ch)
    return v


def golay24(d12: int) -> int:
    """Systematic extended Golay (24,12): 12 data bits, then 11 Golay parity bits, then one overall parity bit."""
    r = d12 << 11
    for i in range(22, 10, -1):
        if r & (1 << i):
            r ^= GOLAY_POLY << (i - 11)
    cw23 = (d12 << 11) | r
    return (cw23 << 1) | (bin(cw23).count("1") & 1)


def conv_encode(u: np.ndarray) -> np.ndarray:
    u = np.concatenate([np.asarray(u, np.uint8), np.zeros(4, np.uint8)])   # 4 flush bits
    reg = np.concatenate([np.zeros(4, np.uint8), u])
    out = np.empty(2 * len(u), np.uint8)
    for n in range(len(u)):
        w = reg[n:n + 5][::-1]                                   # w[k] = u[n-k]
        out[2 * n] = (w[0] ^ w[3] ^ w[4])                       # G1
        out[2 * n + 1] = (w[0] ^ w[1] ^ w[2] ^ w[4])            # G2
    return out


def puncture(x: np.ndarray, p: list[int]) -> np.ndarray:
    keep = np.array([p[i % len(p)] for i in range(len(x))], bool)
    return x[keep]


def interleave(x: np.ndarray) -> np.ndarray:
    """Quadratic permutation polynomial: output bit i is input bit pi(i), pi(i) = (45 i + 92 i^2) mod 368."""
    i = np.arange(FRAME_PAYLOAD_BITS)
    return x[(QPP_F1 * i + QPP_F2 * i * i) % FRAME_PAYLOAD_BITS]


def randomize(x: np.ndarray) -> np.ndarray:
    return x ^ bits(RAND_SEQ)


def to_symbols(b: np.ndarray) -> np.ndarray:
    d = (b[0::2] << 1) | b[1::2]
    return np.array([DIBIT_TO_SYMBOL[int(v)] for v in d], np.int8)


def sync_symbols(word: int) -> np.ndarray:
    return to_symbols(bits(word.to_bytes(2, "big")))


def lsf(dst: int, src: int, type_: int, meta: bytes = bytes(14)) -> bytes:
    body = dst.to_bytes(6, "big") + src.to_bytes(6, "big") + type_.to_bytes(2, "big") + meta
    return body + crc16(body).to_bytes(2, "big")


def _frame(sync: int, payload368: np.ndarray) -> np.ndarray:
    return np.concatenate([sync_symbols(sync), to_symbols(randomize(interleave(payload368)))])


def lsf_frame(lsf30: bytes) -> np.ndarray:
    return _frame(SYNC_LSF, puncture(conv_encode(bits(lsf30)), P1))


def lich(lsf30: bytes, cnt: int) -> bytes:
    return lsf30[5 * cnt:5 * cnt + 5] + bytes([(cnt & 7) << 5])


def lich_bits(l6: bytes) -> np.ndarray:
    v = int.from_bytes(l6, "big")
    out = []
    for k in range(4):
        cw = golay24((v >> (36 - 12 * k)) & 0xFFF)
        out.append(bits(cw.to_bytes(3, "big")))
    return np.concatenate(out)


def stream_frame(lsf30: bytes, index: int, payload16: bytes, last: bool) -> np.ndarray:
    fn = (index & 0x7FFF) | (0x8000 if last else 0)
    t1 = bits(fn.to_bytes(2, "big") + payload16)
    p = np.concatenate([lich_bits(lich(lsf30, index % 6)), puncture(conv_encode(t1), P2)])
    return _frame(SYNC_STREAM, p)


def packet_chunks(data: bytes) -> list[tuple[bytes, bool, int]]:
    """Application data (type specifier included) + CRC-16 -> 25-byte chunks; the last carries EOF and its byte
    count, the others their frame number."""
    full = data + crc16(data).to_bytes(2, "big")
    n = -(-len(full) // 25)
    out = []
    for i in range(n):
        c = full[25 * i:25 * i + 25]
        last = i == n - 1
        out.append((c.ljust(25, b"\x00"), last, len(c) if last else i))
    return out


def packet_frame(chunk25: bytes, eof: bool, counter: int) -> np.ndarray:
    meta = ((1 if eof else 0) << 7) | ((counter & 0x1F) << 2)
    t1 = np.concatenate([bits(chunk25), bits(bytes([meta]), 6)])
    return _frame(SYNC_PACKET, puncture(conv_encode(t1), P3))


def preamble(bert: bool = False) -> np.ndarray:
    a, b = (-3, 3) if bert else (3, -3)
    return np.array([a, b] * 96, np.int8)


def eot() -> np.ndarray:
    return np.tile(sync_symbols(EOT), 24)


def packet_transmission(lsf30: bytes, data: bytes) -> np.ndarray:
    parts = [preamble(), lsf_frame(lsf30)] + [packet_frame(*c) for c in packet_chunks(data)] + [eot()]
    return np.concatenate(parts)


def stream_transmission(lsf30: bytes, payloads: bytes, nframes: int) -> np.ndarray:
    parts = [preamble(), lsf_frame(lsf30)]
    parts += [stream_frame(lsf30, i, payloads[16 * i:16 * i + 16], i == nframes - 1) for i in range(nframes)]
    return np.concatenate(parts + [eot()])
