# SPDX-License-Identifier: MIT
"""Codec chains. int16 8 kHz in, bits, int16 8 kHz out. The Codec 2 sessions are the audio lab's own
(radio-fx = the firmware's c2fx / c2x1600, ref-pinned = float libcodec2); an encoder and a decoder can be mixed,
which is what a DM32 -> Raspberry Pi call is (fixed-point encoder, float decoder)."""
from __future__ import annotations

import ctypes
import functools
import shutil
import subprocess
from pathlib import Path

import numpy as np

from audiolab import codecs

FS = 8000
BUILD = Path(__file__).resolve().parents[1] / "build" / "fp21"
SPF = {3200: 160, 1600: 320}
# 3200 decoder post filter settings of the float decoder: (enable, bass boost, beta, gamma). libcodec2's default is
# (1, 1, 0.2, 0.5) (codec2.c)
POSTFILTERS = {"default": None, "off": (0, 0, 0.0, 0.0), "no_bass": (1, 0, 0.2, 0.5), "strong": (1, 1, 0.4, 0.6)}


def c2_encode(pcm: np.ndarray, mode: int, impl: str) -> bytes:
    spf, out = SPF[mode], bytearray()
    with codecs.open_session(mode, "radio-fx" if impl == "fx" else "ref-pinned") as s:
        for i in range(0, pcm.size // spf * spf, spf):
            out += s.encode(pcm[i:i + spf])
    return bytes(out)


def _ref_lib():
    lib = codecs._Native.load()
    lib.codec2_create.restype = ctypes.c_void_p
    lib.codec2_create.argtypes = [ctypes.c_int]
    lib.codec2_destroy.argtypes = [ctypes.c_void_p]
    lib.codec2_decode.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
    lib.codec2_set_lpc_post_filter.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_float,
                                               ctypes.c_float]
    return lib


def c2_decode(bits: bytes, mode: int, impl: str, postfilter: str = "default") -> np.ndarray:
    spf, out = SPF[mode], []
    if impl == "fx":
        with codecs.open_session(mode, "radio-fx") as s:
            out = [s.decode(bits[i:i + 8]) for i in range(0, len(bits) // 8 * 8, 8)]
            out.append(s.flush())
    else:
        lib = _ref_lib()
        h = lib.codec2_create({3200: 0, 1600: 2}[mode])
        try:
            if POSTFILTERS[postfilter] is not None:
                lib.codec2_set_lpc_post_filter(h, *POSTFILTERS[postfilter])
            for i in range(0, len(bits) // 8 * 8, 8):
                y = np.zeros(spf, np.int16)
                lib.codec2_decode(h, y.ctypes.data, bits[i:i + 8])
                out.append(y)
        finally:
            lib.codec2_destroy(h)
    return np.concatenate(out) if out else np.zeros(0, np.int16)


@functools.cache
def _mbe_lib():
    path = BUILD / "libfp21mbe.so"
    if not path.exists():
        raise codecs.CodecUnavailable(f"{path} is missing: run tools/audio-lab/fp21/build.sh")
    lib = ctypes.CDLL(str(path))
    lib.shim_open.restype = ctypes.c_void_p
    lib.shim_open.argtypes = [ctypes.c_int]
    lib.shim_encode.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
    lib.shim_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
    lib.shim_close.argtypes = [ctypes.c_void_p]
    return lib


def mbe_roundtrip(pcm: np.ndarray, kind: int) -> np.ndarray:
    """kind 2400 (D-STAR-compatible frame) or 4400 (IMBE, P25 full rate). Separate encoder and decoder contexts."""
    lib = _mbe_lib()
    enc, dec = lib.shim_open(kind), lib.shim_open(kind)
    n = lib.shim_frame_bytes(kind)
    out = []
    try:
        for i in range(0, pcm.size // 160 * 160, 160):
            frame = np.ascontiguousarray(pcm[i:i + 160], np.int16)
            bits = ctypes.create_string_buffer(n)
            lib.shim_encode(enc, frame.ctypes.data, bits)
            y = np.zeros(160, np.int16)
            lib.shim_decode(dec, bits.raw, y.ctypes.data)
            out.append(y)
    finally:
        lib.shim_close(enc)
        lib.shim_close(dec)
    return np.concatenate(out)


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _ffmpeg(args: list[str], data: bytes) -> bytes:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin" if not data else "-y", *args],
                       input=data or None, capture_output=True, timeout=120)
    if r.returncode != 0:
        raise codecs.CodecError(f"ffmpeg failed: {r.stderr.decode(errors='replace')[-300:]}")
    return r.stdout


def opus_roundtrip(pcm: np.ndarray, bitrate: int) -> tuple[np.ndarray, int]:
    """Opus (narrowband input, VOIP) at a nominal bitrate, as a store-and-forward file. Returns (pcm, file bytes)."""
    ogg = _ffmpeg(["-f", "s16le", "-ar", "8000", "-ac", "1", "-i", "pipe:0", "-c:a", "libopus", "-b:a", str(bitrate),
                   "-application", "voip", "-f", "ogg", "pipe:1"], pcm.astype("<i2").tobytes())
    raw = _ffmpeg(["-i", "pipe:0", "-f", "s16le", "-ar", "8000", "-ac", "1", "pipe:1"], ogg)
    return np.frombuffer(raw, "<i2").astype(np.int16), len(ogg)


def decode_any_audio(path: Path) -> np.ndarray:
    """An OGG/Opus (the gateway's copy of a call) as 8 kHz int16."""
    raw = _ffmpeg(["-i", str(path), "-f", "s16le", "-ar", "8000", "-ac", "1", "pipe:1"], b"")
    return np.frombuffer(raw, "<i2").astype(np.int16)
