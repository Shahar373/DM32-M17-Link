# SPDX-License-Identifier: MIT
"""The candidate 40 ms voice frames and the robust data frame: bits <-> the 184 symbols (levels +-1, +-3) behind an 8-symbol sync word.

All of them use the radio's one usable waveform: 4800 symbols/s, outer deviation 2400 Hz. "2L" frames send only the outer symbols, one bit
each: the same waveform, half the bits, twice the distance. Nothing here is a wire format anyone uses yet."""
from __future__ import annotations

import dataclasses

import numpy as np

from hdlab import fec, hdproto as H
from hdlab.voiceframe import SCHEMES, ConvVoice

SYMS = 184
CRC6 = 0x27                                   # x^6 + x^5 + x^2 + x + 1 (as in CDMA2000); init all ones


def crc6(b):
    """Rows of bits -> (N, 6) bits."""
    b = np.atleast_2d(b).astype(np.uint8)
    r = np.full(len(b), 0x3F, np.uint8)
    for i in range(b.shape[1]):
        top = (r >> 5) ^ b[:, i]
        r = ((r << 1) & 0x3F) ^ np.where(top & 1, CRC6, 0).astype(np.uint8)
    return ((r[:, None] >> np.arange(5, -1, -1)) & 1).astype(np.uint8)


def bits_to_levels(b, two):
    b = np.asarray(b, np.int64)
    if two:
        return 3.0 - 6.0 * b
    return np.array([1.0, 3.0, -1.0, -3.0])[b[..., 0::2] * 2 + b[..., 1::2]]


def levels_to_llr(s, two):
    """Level-normalised symbols -> bit metrics, positive = 0. The two-level metric is the symbol itself."""
    if two:
        return np.asarray(s, float)
    a = np.abs(s)
    out = np.empty((*s.shape[:-1], s.shape[-1] * 2))
    out[..., 0::2] = np.where(a > 2, 2 * a - 2, a) * np.sign(s)
    out[..., 1::2] = 2 - a
    return out


@dataclasses.dataclass(frozen=True)
class Robust:
    """sig + voice (+ CRC-6) + 6 tail bits, one K = 7 code, evenly punctured to 184 symbols."""
    name: str
    voice: int                                # bits per 40 ms
    two: bool                                 # outer symbols only
    gens: tuple = fec.K7
    sig: int = 16
    crc: bool = True

    @property
    def info(self):
        return self.sig + self.voice + (6 if self.crc else 0) + 6

    @property
    def coded(self):
        return SYMS * (1 if self.two else 2)

    @property
    def rate(self):
        return self.info / self.coded

    def _maps(self):
        full = self.info * len(self.gens)
        rep = -(-self.coded // full)          # a very low rate repeats the code word
        return full, rep, fec.punct(full * rep, self.coded), fec.interleaver(self.coded), fec.scramble_seq(self.coded)

    def bits(self, voice, sig):
        """-> (N, coded) channel bits."""
        full, rep, m, il, wh = self._maps()
        u = np.concatenate([np.atleast_2d(sig), np.atleast_2d(voice)], 1).astype(np.uint8)
        if self.crc:
            u = np.concatenate([u, crc6(u)], 1)
        u = np.concatenate([u, np.zeros((len(u), 6), np.uint8)], 1)
        x = np.empty((len(u), self.coded), np.uint8)
        x[:, il] = np.tile(fec.conv(u, self.gens), (1, rep))[:, m]
        return x ^ wh

    def encode(self, voice, sig):
        return bits_to_levels(self.bits(voice, sig), self.two)

    def decode_llr(self, L):
        """-> (voice, sig, disagreeing channel bits, accepted)"""
        full, rep, m, il, wh = self._maps()
        L = (np.atleast_2d(L) * (1 - 2.0 * wh))[:, il]
        f = np.zeros((len(L), full * rep), np.float32)
        f[:, m] = L
        u = fec.viterbi(f.reshape(len(L), rep, full).sum(1), self.gens)
        errs = ((L < 0) != np.tile(fec.conv(u, self.gens), (1, rep))[:, m].astype(bool)).sum(1)
        n = self.sig + self.voice
        ok = ~(crc6(u[:, :n]) != u[:, n:n + 6]).any(1) if self.crc else np.ones(len(u), bool)
        return u[:, self.sig:n], u[:, :self.sig], errs, ok

    def decode(self, s):
        return self.decode_llr(levels_to_llr(np.atleast_2d(s), self.two))


@dataclasses.dataclass(frozen=True)
class Old:
    """A frame of the earlier study behind the same interface. accept: disagreeing channel bits a receiver still trusts."""
    name: str
    scheme: object
    limit: int
    two: bool = False

    @property
    def voice(self):
        return self.scheme.voice

    @property
    def sig(self):
        return self.scheme.sig

    @property
    def rate(self):
        return self.scheme.budget["code_rate"]

    coded = 368

    def bits(self, voice, sig):
        return self.scheme.encode(voice, sig)

    def encode(self, voice, sig):
        return bits_to_levels(self.bits(voice, sig), False)

    def decode_llr(self, L):
        v, s, e = self.scheme.decode(L)
        return v, s, e, e <= self.limit

    def decode(self, s):
        return self.decode_llr(levels_to_llr(np.atleast_2d(s), False))


# key -> frame. "protected": the voice bits a codec cannot lose (IMBE's seven uncoded bits per codec frame are excluded, as before)
FRAMES = {
    "std": Old("M17 voice frame (Codec2 3200, or 1600 + data)", SCHEMES["m17_3200"], 22),
    "hd": Old("HD LIVE, IMBE 4400", SCHEMES["imbe_uep_k7"], 40),
    "c32k7": Robust("Codec2 3200, K = 7 rate 0.42", 128, False, fec.K7_3),
    "mbe24": Old("MBE 2400, K = 7 rate 0.32", SCHEMES["mbe2400_k7r4"], 90),
    "c16r4": Robust("Codec2 1600, K = 7 rate 1/4, four levels", 64, False, fec.K7_4),
    "c16x2": Robust("Codec2 1600, K = 7 rate 1/2, outer symbols only", 64, True),
    "mbe24x2": Robust("MBE 2400, K = 7 rate 0.67, outer symbols only", 96, True)}


def protected(key):
    f = FRAMES[key]
    if key != "hd":
        return np.arange(f.voice)
    o = np.asarray(f.scheme.order)[:88 - 7]
    return np.concatenate([o, 88 + o])


# ---- robust data: one frame, own CRC-16 --------------------------------------------------------------------------------------------------
@dataclasses.dataclass(frozen=True)
class DataFrame:
    """index 8 | payload | CRC-16 masked with the session, two-level rate ~1/2. A repeated frame is added softly to the copy kept before."""
    payload: int = 7                          # bytes

    @property
    def inner(self):
        return Robust("robust data", 8 + 8 * self.payload + 16, True, sig=0, crc=False)

    def bits(self, index, payload, session):
        p = np.concatenate([H.ibits(index, 8), np.unpackbits(np.frombuffer(payload.ljust(self.payload, b"\0"), np.uint8))])
        return self.inner.bits(H.seal(p, session)[None], np.zeros((1, 0), np.uint8))[0]

    def decode_llr(self, L, session):
        u = self.inner.decode_llr(L)[0][0]
        return (H.bint(u[:8]), np.packbits(u[8:8 + 8 * self.payload]).tobytes()) if H.check(u, session) else None
FRAMES["mbe24r3"] = Robust("MBE 2400, K = 7 rate 0.34, four levels, CRC-6", 96, False, fec.K7_3)
