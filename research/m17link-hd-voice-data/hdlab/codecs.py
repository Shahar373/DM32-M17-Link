# SPDX-License-Identifier: MIT
"""Speech codecs as (encode -> list of frames, decode). 8 kHz int16 in and out. A frame that is None is a lost frame: the decoder conceals.

Codec 2 and the MBE codecs reuse tools/audio-lab/fp21 (build.sh there); AMR-NB, Speex and Opus come from bench/build_codecs.sh."""
from __future__ import annotations

import ctypes as C
import functools
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parents[1] / "tools" / "audio-lab"))
from fp21 import vocoders as V  # noqa: E402

BUILD = HERE / "_work" / "codecs"
FS = 8000


@functools.cache
def _lib(name):
    p = BUILD / name
    if not p.exists():
        raise FileNotFoundError(f"{p}: run bench/build_codecs.sh")
    return C.CDLL(str(p))


def _blocks(pcm, n):
    return [np.ascontiguousarray(pcm[i:i + n], np.int16) for i in range(0, pcm.size // n * n, n)]


class Codec2:
    ms = 20

    def __init__(self, enc="fx", dec="ref"):
        self.enc, self.dec, self.bits = enc, dec, 64

    def encode(self, pcm):
        b = V.c2_encode(pcm, 3200, self.enc)
        return [b[i:i + 8] for i in range(0, len(b), 8)]

    def decode(self, frames):
        # libcodec2 has no concealment of its own: a lost frame repeats the last good one at most twice, then encoded silence
        out, last, n = [], bytes.fromhex("000009439ce42108"), 0
        sil = last
        for f in frames:
            n = 0 if f is not None else n + 1
            last = f if f is not None else last
            out.append(last if n <= 2 else sil)
        return V.c2_decode(b"".join(out), 3200, self.dec)


class Mbe:
    ms = 20

    def __init__(self, kind):
        self.kind, self.bits = kind, 88 if kind == 4400 else 48

    def encode(self, pcm):
        lib = V._mbe_lib()
        h, n, out = lib.shim_open(self.kind), lib.shim_frame_bytes(self.kind), []
        for x in _blocks(pcm, 160):
            b = C.create_string_buffer(n)
            lib.shim_encode(h, x.ctypes.data, b)
            out.append(b.raw)
        lib.shim_close(h)
        return out

    def decode(self, frames):
        lib = V._mbe_lib()
        h, n, out = lib.shim_open(self.kind), lib.shim_frame_bytes(self.kind), []
        # an unused pitch code (252) is how the decoder is told "lost": it repeats up to 4 frames, then mutes
        bad = bytes([0xFC]) + bytes(n - 2) + b"\xff" if self.kind == 4400 else None
        last = None
        for f in frames:
            y = np.zeros(160, np.int16)
            g = f if f is not None else (bad if bad else last)
            if g is not None:
                lib.shim_decode(h, g, y.ctypes.data)
            last = f if f is not None else last
            out.append(y)
        lib.shim_close(h)
        return np.concatenate(out)


class AmrNb:
    """3GPP AMR narrowband. Frames are the RFC 4867 octets: a header octet, then bits in order of importance (class A first)."""
    ms = 20
    MODES = {4750: (0, 95), 5150: (1, 103), 5900: (2, 118), 6700: (3, 134), 7950: (5, 159), 12200: (7, 244)}

    def __init__(self, rate):
        self.mode, self.bits = self.MODES[rate]

    def encode(self, pcm):
        lib = _lib("libopencore-amrnb.so")
        lib.Encoder_Interface_init.restype = C.c_void_p
        h, out = C.c_void_p(lib.Encoder_Interface_init(0)), []
        for x in _blocks(pcm, 160):
            b = C.create_string_buffer(64)
            n = lib.Encoder_Interface_Encode(h, self.mode, C.c_void_p(x.ctypes.data), b, 0)
            out.append(b.raw[1:n])
        lib.Encoder_Interface_exit(h)
        return out

    def decode(self, frames):
        lib = _lib("libopencore-amrnb.so")
        lib.Decoder_Interface_init.restype = C.c_void_p
        h, out = C.c_void_p(lib.Decoder_Interface_init()), []
        hdr = bytes([self.mode << 3 | 4])
        for f in frames:
            y = np.zeros(160, np.int16)
            lib.Decoder_Interface_Decode(h, hdr + (f if f is not None else bytes(32)), C.c_void_p(y.ctypes.data), int(f is None))
            out.append(y)
        lib.Decoder_Interface_exit(h)
        return np.concatenate(out)


class _SpxBits(C.Structure):
    _fields_ = [("chars", C.c_void_p), ("nbBits", C.c_int), ("charPtr", C.c_int), ("bitPtr", C.c_int), ("owner", C.c_int),
                ("overflow", C.c_int), ("buf_size", C.c_int), ("r1", C.c_int), ("r2", C.c_void_p)]


class Speex:
    ms = 20
    BITS = {2: 119, 3: 160, 4: 160, 5: 220}          # quality: 5950, 8000, 8000, 11000 bit/s

    def __init__(self, quality=2):
        self.q, self.bits = quality, self.BITS[quality]

    def encode(self, pcm):
        lib = _lib("libspeex.so")
        lib.speex_lib_get_mode.restype = lib.speex_encoder_init.restype = C.c_void_p
        h = C.c_void_p(lib.speex_encoder_init(C.c_void_p(lib.speex_lib_get_mode(0))))
        b, out = _SpxBits(), []
        lib.speex_bits_init(C.byref(b))
        for req, val in ((4, self.q), (16, 3)):      # SPEEX_SET_QUALITY, SPEEX_SET_COMPLEXITY
            lib.speex_encoder_ctl(h, req, C.byref(C.c_int(val)))
        for x in _blocks(pcm, 160):
            lib.speex_bits_reset(C.byref(b))
            lib.speex_encode_int(h, C.c_void_p(x.ctypes.data), C.byref(b))
            buf = C.create_string_buffer(64)
            n = lib.speex_bits_write(C.byref(b), buf, 64)
            out.append(buf.raw[:n])
        lib.speex_encoder_destroy(h)
        return out

    def decode(self, frames):
        lib = _lib("libspeex.so")
        lib.speex_lib_get_mode.restype = lib.speex_decoder_init.restype = C.c_void_p
        h = C.c_void_p(lib.speex_decoder_init(C.c_void_p(lib.speex_lib_get_mode(0))))
        lib.speex_decoder_ctl(h, 0, C.byref(C.c_int(1)))
        b, out = _SpxBits(), []
        lib.speex_bits_init(C.byref(b))
        for f in frames:
            y = np.zeros(160, np.int16)
            if f is not None:
                lib.speex_bits_read_from(C.byref(b), f, len(f))
            lib.speex_decode_int(h, C.byref(b) if f is not None else None, C.c_void_p(y.ctypes.data))
            out.append(y)
        lib.speex_decoder_destroy(h)
        return np.concatenate(out)


class Opus:
    """Raw Opus packets, constant bitrate, VOIP. No Ogg container."""

    def __init__(self, rate, ms=20, vbr=False):
        self.rate, self.ms, self.vbr, self.bits = rate, ms, vbr, rate * ms // 1000

    def encode(self, pcm):
        lib = _lib("libopus.so")
        lib.opus_encoder_create.restype = C.c_void_p
        err, n = C.c_int(), FS * self.ms // 1000
        h, out = C.c_void_p(lib.opus_encoder_create(FS, 1, 2048, C.byref(err))), []
        for req, val in ((4002, self.rate), (4006, int(self.vbr)), (4010, 10), (4024, 3001)):   # bitrate, VBR, complexity, voice
            lib.opus_encoder_ctl(h, req, C.c_int(val))
        for x in _blocks(pcm, n):
            b = C.create_string_buffer(1000)
            k = lib.opus_encode(h, C.c_void_p(x.ctypes.data), n, b, self.bits // 8 if not self.vbr else 1000)
            if k < 0:
                raise RuntimeError(f"opus_encode {k}")
            out.append(b.raw[:k])
        lib.opus_encoder_destroy(h)
        return out

    def decode(self, frames):
        lib = _lib("libopus.so")
        lib.opus_decoder_create.restype = C.c_void_p
        err, n = C.c_int(), FS * self.ms // 1000
        h, out = C.c_void_p(lib.opus_decoder_create(FS, 1, C.byref(err))), []
        for f in frames:
            y = np.zeros(n, np.int16)
            lib.opus_decode(h, f, 0 if f is None else len(f), C.c_void_p(y.ctypes.data), n, 0)
            out.append(y)
        lib.opus_decoder_destroy(h)
        return np.concatenate(out)


CODECS = {
    "codec2_3200_fx": lambda: Codec2("fx"), "codec2_3200_float": lambda: Codec2("ref"),
    "mbe_2400": lambda: Mbe(2400), "imbe_4400": lambda: Mbe(4400),
    "amr_4750": lambda: AmrNb(4750), "amr_5900": lambda: AmrNb(5900), "amr_7950": lambda: AmrNb(7950),
    "speex_5950": lambda: Speex(2), "speex_8000": lambda: Speex(3),
    "opus_6000_60ms": lambda: Opus(6000, 60), "opus_6000": lambda: Opus(6000), "opus_8000": lambda: Opus(8000), "opus_12000": lambda: Opus(12000),
    "opus_16000": lambda: Opus(16000), "opus_24000": lambda: Opus(24000)}
