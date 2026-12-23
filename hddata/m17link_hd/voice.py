# SPDX-License-Identifier: MIT
"""Recorded voice messages: a small container of constant-size codec frames, and the codecs when this computer has them.

Body (8 bytes, then the frames back to back; big-endian):
    0 codec u8   1 flags u8 (bit 0: synthetic test audio)   2 frames u16   4 frame bytes u8   5 frame ms u8   6 zero u16

Codecs are never part of this repository and are loaded at run time:
  * IMBE 4400: RadioFoundry's fixed-point code through tools/audio-lab/fp21/build.sh, or $M17LINK_HD_MBE. Patent and licence questions are open
    (research/m17link-hd-voice-data/CODEC_COMPARISON.md); research use on this computer only.
  * Opus: the system's libopus, the research build, or $M17LINK_HD_OPUS. Constant bitrate, raw packets, no Ogg.
A message can be sent, received, checked and stored without any codec; only encoding and playing need one."""
from __future__ import annotations

import ctypes as C
import ctypes.util
import os
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RATE, MAX_SECONDS = 8000, 60
HDR = struct.Struct(">BBHBBH")
F_SYNTHETIC = 1


class VoiceError(ValueError):
    pass


class CodecUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Codec:
    id: int
    name: str
    frame_ms: int
    frame_bytes: int

    @property
    def bps(self):
        return self.frame_bytes * 8000 // self.frame_ms

    def size(self, seconds):
        """Bytes of a whole object (envelope, header, frames) for so much speech."""
        return 10 + HDR.size + -(-round(seconds * 1000) // self.frame_ms) * self.frame_bytes


IMBE = Codec(1, "imbe_4400", 20, 11)
OPUS_6, OPUS_8, OPUS_12, OPUS_16 = (Codec(i, f"opus_{r}", ms, r * ms // 8000) for i, r, ms in ((2, 6000, 60), (3, 8000, 20), (4, 12000, 20), (5, 16000, 20)))
CODECS = {c.name: c for c in (IMBE, OPUS_6, OPUS_8, OPUS_12, OPUS_16)}
BY_ID = {c.id: c for c in CODECS.values()}


@dataclass(frozen=True)
class Recording:
    codec: Codec
    frames: tuple
    synthetic: bool = False

    @property
    def duration_s(self):
        return len(self.frames) * self.codec.frame_ms / 1000

    def pack(self) -> bytes:
        c = self.codec
        if not self.frames or self.duration_s > MAX_SECONDS or any(len(f) != c.frame_bytes for f in self.frames):
            raise VoiceError("a voice message is 1 frame to 60 s of equal frames")
        return HDR.pack(c.id, F_SYNTHETIC if self.synthetic else 0, len(self.frames), c.frame_bytes, c.frame_ms, 0) + b"".join(self.frames)

    @classmethod
    def unpack(cls, b: bytes) -> "Recording":
        if len(b) < HDR.size:
            raise VoiceError("voice header")
        cid, flags, n, fb, ms, zero = HDR.unpack_from(b)
        c = BY_ID.get(cid)
        if c is None:
            raise VoiceError(f"unknown voice codec {cid}")
        if (fb, ms) != (c.frame_bytes, c.frame_ms) or zero or flags & ~F_SYNTHETIC or not n or n * ms > MAX_SECONDS * 1000 or len(b) != HDR.size + n * fb:
            raise VoiceError("voice header and length disagree")
        return cls(c, tuple(b[HDR.size + i * fb:HDR.size + (i + 1) * fb] for i in range(n)), bool(flags & F_SYNTHETIC))


# ---- codecs ----------------------------------------------------------------------------------------------------------
def _load(env, *paths):
    for p in [os.environ.get(env), *paths]:
        if p:
            try:
                return C.CDLL(str(p))
            except OSError:
                pass
    raise CodecUnavailable(f"no library found (set {env}; see hddata/README.md)")


def _mbe():
    L = _load("M17LINK_HD_MBE", ROOT / "tools/audio-lab/build/fp21/libfp21mbe.so")
    L.shim_open.restype, L.shim_open.argtypes = C.c_void_p, [C.c_int]
    L.shim_encode.argtypes, L.shim_decode.argtypes = [C.c_void_p, C.c_void_p, C.c_char_p], [C.c_void_p, C.c_char_p, C.c_void_p]
    L.shim_close.argtypes = [C.c_void_p]
    return L


def _opus():
    L = _load("M17LINK_HD_OPUS", ROOT / "research/m17link-hd-voice-data/_work/codecs/libopus.so", ctypes.util.find_library("opus"), "libopus.so.0")
    L.opus_encoder_create.restype = L.opus_decoder_create.restype = C.c_void_p
    L.opus_encode.argtypes = [C.c_void_p, C.c_void_p, C.c_int, C.c_char_p, C.c_int32]
    L.opus_decode.argtypes = [C.c_void_p, C.c_char_p, C.c_int32, C.c_void_p, C.c_int, C.c_int]
    L.opus_encoder_destroy.argtypes = L.opus_decoder_destroy.argtypes = [C.c_void_p]
    return L


def available(name: str) -> bool:
    try:
        _mbe() if CODECS[name] is IMBE else _opus()
        return True
    except CodecUnavailable:
        return False


def encode(pcm: np.ndarray, name: str = "imbe_4400", synthetic=False) -> Recording:
    """8 kHz mono int16 -> Recording. The last frame is filled with silence."""
    c = CODECS[name]
    n = RATE * c.frame_ms // 1000
    pcm = np.asarray(pcm, np.int16)
    if not 0 < pcm.size <= MAX_SECONDS * RATE:
        raise VoiceError(f"a voice message is at most {MAX_SECONDS} s")
    blocks = np.concatenate([pcm, np.zeros(-pcm.size % n, np.int16)]).reshape(-1, n)
    out = []
    if c is IMBE:
        L = _mbe()
        h = L.shim_open(4400)
        for x in blocks:
            b = C.create_string_buffer(c.frame_bytes)
            L.shim_encode(h, np.ascontiguousarray(x).ctypes.data, b)
            out.append(b.raw)
        L.shim_close(h)
    else:
        L, err = _opus(), C.c_int()
        h = L.opus_encoder_create(RATE, 1, 2048, C.byref(err))
        if err.value or not h:
            raise VoiceError(f"opus encoder: {err.value}")
        for req, v in ((4002, c.bps), (4006, 0), (4010, 10), (4024, 3001)):       # bitrate, constant, complexity, voice
            L.opus_encoder_ctl(C.c_void_p(h), req, C.c_int(v))
        for x in blocks:
            b = C.create_string_buffer(1000)
            k = L.opus_encode(h, np.ascontiguousarray(x).ctypes.data, n, b, c.frame_bytes)
            if k != c.frame_bytes:
                raise VoiceError(f"opus gave {k} bytes, expected {c.frame_bytes}")
            out.append(b.raw[:k])
        L.opus_encoder_destroy(h)
    return Recording(c, tuple(out), synthetic)


def decode(r: Recording) -> np.ndarray:
    n, out = RATE * r.codec.frame_ms // 1000, []
    if r.codec is IMBE:
        L = _mbe()
        h = L.shim_open(4400)
        for f in r.frames:
            y = np.zeros(n, np.int16)
            L.shim_decode(h, f, y.ctypes.data)
            out.append(y)
        L.shim_close(h)
    else:
        L, err = _opus(), C.c_int()
        h = L.opus_decoder_create(RATE, 1, C.byref(err))
        if err.value or not h:
            raise VoiceError(f"opus decoder: {err.value}")
        for f in r.frames:
            y = np.zeros(n, np.int16)
            if L.opus_decode(h, f, len(f), y.ctypes.data, n, 0) != n:
                L.opus_decoder_destroy(h)
                raise VoiceError("opus cannot decode a frame")
            out.append(y)
        L.opus_decoder_destroy(h)
    return np.concatenate(out)
