# SPDX-License-Identifier: MIT
"""40 ms voice frames of 368 payload bits (+ 16 sync bits = 192 dibits at 4800 symbols/s): today's M17 frame and the HD candidates.

Every scheme maps `voice` bits (two codec frames) and `sig` bits (metadata) to 368 channel bits and back. Voice bits are given most
important first; the last `unc` of them go out uncoded."""
from __future__ import annotations

import dataclasses

import numpy as np

from . import fec

# IMBE bits, most important first. u7 (81..87) is not uniformly unimportant: 85 and 86 are the pitch's low bits (2.3 and 1.9 dB of distance when
# wrong, against 0.3..0.5 dB for their neighbours; bench/voice_channel.py), and 87 is never used. So the seven uncoded bits are 79..84 and 87.
IMBE_ORDER = (*range(0, 79), 85, 86, *range(79, 85), 87)
WHITE = fec.scramble_seq(368)
IL = fec.interleaver(368)


def two_frames(order: list[int], bits: int, unc_each: int) -> np.ndarray:
    """Bit order for two codec frames: both protected parts, then both unprotected tails."""
    a = np.asarray(order)
    p, u = a[:bits - unc_each], a[bits - unc_each:]
    return np.concatenate([p, p + bits, u, u + bits])


@dataclasses.dataclass(frozen=True)
class ConvVoice:
    name: str
    codec_bits: int                         # per 20 ms
    unc_each: int = 0
    sig: int = 16
    gens: tuple = fec.K5
    order: tuple = ()

    @property
    def voice(self):
        return 2 * self.codec_bits

    @property
    def tail(self):
        return max(g.bit_length() for g in self.gens) - 1

    @property
    def info(self):
        return self.sig + self.voice - 2 * self.unc_each + self.tail

    @property
    def budget(self):
        return {"sync": 16, "sig": self.sig, "voice_coded": self.voice - 2 * self.unc_each, "tail": self.tail, "coded_after_puncture": 368 - 2 * self.unc_each,
                "voice_uncoded": 2 * self.unc_each, "total": 384, "code_rate": round(self.info / (368 - 2 * self.unc_each), 4)}

    def _order(self):
        return two_frames(self.order or range(self.codec_bits), self.codec_bits, self.unc_each)

    def encode(self, voice, sig):
        v = np.atleast_2d(voice)[:, self._order()]
        n = 2 * self.unc_each
        prot, unc = v[:, :self.voice - n], v[:, self.voice - n:]
        u = np.concatenate([np.atleast_2d(sig), prot, np.zeros((len(v), self.tail), np.uint8)], 1).astype(np.uint8)
        c = fec.conv(u, self.gens)[:, fec.punct(self.info * len(self.gens), 368 - n)]
        x = np.empty((len(v), 368), np.uint8)
        x[:, IL] = np.concatenate([c, unc], 1)
        return x ^ WHITE

    def decode(self, L):
        """-> (voice bits, sig bits, channel bits that disagree with the decoded path)"""
        L = (np.atleast_2d(L) * (1 - 2.0 * WHITE))[:, IL]
        n = 2 * self.unc_each
        m = fec.punct(self.info * len(self.gens), 368 - n)
        full = np.zeros((len(L), m.size), np.float32)
        full[:, m] = L[:, :368 - n]
        u = fec.viterbi(full, self.gens)
        errs = ((L[:, :368 - n] < 0) != fec.conv(u, self.gens)[:, m].astype(bool)).sum(1)
        v = np.empty((len(L), self.voice), np.uint8)
        v[:, self._order()] = np.concatenate([u[:, self.sig:self.sig + self.voice - n], (L[:, 368 - n:] < 0).astype(np.uint8)], 1)
        return v, u[:, :self.sig], errs


class M17Voice:
    """The standard frame: 96 LICH bits (4 Golay words) and 144 + 4 bits through the K = 5 code, P2 puncturing (every 12th dropped)."""
    name, codec_bits, voice, sig = "M17 voice 3200", 64, 128, 48
    P2 = np.array(([1] * 11 + [0]) * 25)[:296].astype(bool)
    budget = {"sync": 16, "lich": 96, "frame_number": 16, "voice_coded": 128, "tail": 4, "coded_after_puncture": 272, "total": 384, "code_rate": round(148 / 272, 4)}

    def encode(self, voice, sig, fn=0):
        v = np.atleast_2d(voice)
        u = np.concatenate([np.full((len(v), 16), fn & 1), v, np.zeros((len(v), 4), int)], 1).astype(np.uint8)
        x = np.empty((len(v), 368), np.uint8)
        x[:, IL] = np.concatenate([fec.golay24(sig).reshape(len(v), 96), fec.conv(u)[:, self.P2]], 1)
        return x ^ WHITE                    # the whitening is not M17's: irrelevant to the error rate

    def decode(self, L):
        L = (np.atleast_2d(L) * (1 - 2.0 * WHITE))[:, IL]
        s, _ = fec.block_decode(L[:, :96].reshape(-1, 24), "golay")
        full = np.zeros((len(L), 296), np.float32)
        full[:, self.P2] = L[:, 96:]
        u = fec.viterbi(full)
        errs = ((L[:, 96:] < 0) != fec.conv(u)[:, self.P2].astype(bool)).sum(1)
        return u[:, 16:144], s.reshape(len(L), 48), errs


class P25Style:
    """IMBE behind P25's own block codes (4 Golay(23,12), 3 Hamming(15,11), 7 uncoded = 144 bits) and 3 Golay(24,12) words of metadata."""
    name, codec_bits, voice, sig = "IMBE 4400, P25 block codes", 88, 176, 36
    budget = {"sync": 16, "sig_golay": 72, "voice_block_coded": 288, "spare": 8, "total": 384, "code_rate": round((176 + 36) / 360, 4)}

    def encode(self, voice, sig):
        v = np.atleast_2d(voice).reshape(-1, 88)
        g = fec.golay24(v[:, :48].reshape(-1, 12))[:, :23].reshape(len(v), 92)
        h = v[:, 48:81].reshape(-1, 11)
        h = fec._book("hamming")[1][h @ (1 << np.arange(10, -1, -1))].reshape(len(v), 45)
        w = np.concatenate([g, h, v[:, 81:]], 1).reshape(-1, 288)
        x = np.empty((len(w), 368), np.uint8)
        x[:, IL] = np.concatenate([fec.golay24(sig).reshape(len(w), 72), w, np.zeros((len(w), 8), np.uint8)], 1)
        return x ^ WHITE

    def decode(self, L):
        L = (np.atleast_2d(L) * (1 - 2.0 * WHITE))[:, IL]
        s, _ = fec.block_decode(L[:, :72].reshape(-1, 24), "golay")
        w = L[:, 72:360].reshape(-1, 144)
        g, e = fec.block_decode(w[:, :92].reshape(-1, 23), "golay23")
        h, f = fec.block_decode(w[:, 92:137].reshape(-1, 15), "hamming")
        v = np.concatenate([g.reshape(-1, 48), h.reshape(-1, 33), (w[:, 137:] < 0).astype(np.uint8)], 1)
        return v.reshape(-1, 176), s.reshape(len(L), 36), e.reshape(-1, 8).sum(1) + f.reshape(-1, 6).sum(1)


SCHEMES = {
    "m17_3200": M17Voice(),
    "imbe_paper": ConvVoice("IMBE 4400, FP2.1 paper design (16-bit frame number)", 88),
    "imbe_uep_k5": ConvVoice("IMBE 4400, 7 bits uncoded, K = 5", 88, 7, order=IMBE_ORDER),
    "imbe_uep_k7": ConvVoice("IMBE 4400, 7 bits uncoded, K = 7", 88, 7, gens=fec.K7, order=IMBE_ORDER),
    "imbe_p25": P25Style(),
    "amr475_k5": ConvVoice("AMR 4.75, all coded, K = 5", 95),
    "amr475_uep_k5": ConvVoice("AMR 4.75, last 20 uncoded, K = 5", 95, 20),
    "amr475_uep_k7": ConvVoice("AMR 4.75, last 20 uncoded, K = 7", 95, 20, gens=fec.K7),
    "amr590_uep_k7": ConvVoice("AMR 5.90, last 28 uncoded, K = 7", 118, 28, gens=fec.K7),
    "mbe2400_k7r4": ConvVoice("MBE 2400, all coded, K = 7 rate 1/3 (from 1/4)", 48, 0, gens=fec.K7_4)}
