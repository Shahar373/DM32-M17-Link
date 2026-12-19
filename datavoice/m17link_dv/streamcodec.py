# SPDX-License-Identifier: MIT
"""Stateful, bounded Codec 2 <-> M17 stream-payload conversion.

`m17link.voice_msg.Codec2` encodes whole clips with a fresh codec state per call. A live or paced voice stream needs
one codec state kept across chunks, and nothing larger than one 40 ms frame buffered: that is what these classes do.
They use the same libcodec2 handle type, so the bit streams equal `Codec2.encode` for the same PCM (tested).

M17 payload layout (spec 2.2.0, stream frames of 16 bytes every 40 ms):
  3200  : two 8-byte Codec 2 frames (2 x 160 samples)           -> LSF data type 2
  1600  : one 8-byte Codec 2 frame (320 samples) + 8 data bytes -> LSF data type 3
"""
from __future__ import annotations

import ctypes as C

import numpy as np

from m17link.voice_msg import Codec2, VoiceError

SAMPLES_PER_PAYLOAD = 320          # 40 ms at 8 kHz in both modes
PAYLOAD = 16
_MODE = {3200: 0, 1600: 2}          # libcodec2 CODEC2_MODE_*


def _lib(codec: Codec2 | None):
    c = codec or Codec2()
    if not c.available:
        raise VoiceError(c.problem)
    return c


class StreamEncoder:
    """PCM chunks in, 16-byte M17 payloads out. Holds < 40 ms of PCM between calls (bounded)."""

    def __init__(self, mode: int = 3200, codec: Codec2 | None = None):
        if mode not in _MODE:
            raise VoiceError("mode must be 3200 or 1600")
        self.mode, self._c = mode, _lib(codec)
        self._h = self._c.lib.codec2_create(_MODE[mode])
        self._n, self._nb = self._c.geometry(mode)
        self._buf = np.zeros(0, "<i2")
        self.payloads = 0

    def close(self) -> None:
        if self._h:
            self._c.lib.codec2_destroy(self._h)
            self._h = None

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001
            pass

    def _enc(self, pcm: np.ndarray) -> bytes:
        out = C.create_string_buffer(self._nb)
        self._c.lib.codec2_encode(self._h, out, np.ascontiguousarray(pcm).ctypes.data_as(C.POINTER(C.c_short)))
        return out.raw

    def feed(self, pcm: np.ndarray, data: bytes = b"") -> list[bytes]:
        """Whole 40 ms payloads available so far. `data` (1600 only) supplies 8 bytes per payload, zero padded."""
        self._buf = np.concatenate([self._buf, np.asarray(pcm, "<i2")])
        out = []
        while len(self._buf) >= SAMPLES_PER_PAYLOAD:
            blk, self._buf = self._buf[:SAMPLES_PER_PAYLOAD], self._buf[SAMPLES_PER_PAYLOAD:]
            out.append(self._payload(blk, data[8 * self.payloads:8 * self.payloads + 8]))
        return out

    def _payload(self, blk: np.ndarray, data: bytes) -> bytes:
        self.payloads += 1
        if self.mode == 3200:
            return self._enc(blk[:160]) + self._enc(blk[160:])
        return self._enc(blk) + data.ljust(8, b"\x00")[:8]

    def flush(self, data: bytes = b"") -> list[bytes]:
        """The final partial block, zero padded to a whole payload (at most 39 ms of padding)."""
        if not len(self._buf):
            return []
        blk = np.concatenate([self._buf, np.zeros(SAMPLES_PER_PAYLOAD - len(self._buf), "<i2")])
        self._buf = np.zeros(0, "<i2")
        return [self._payload(blk, data[8 * self.payloads:8 * self.payloads + 8])]


class StreamDecoder:
    """16-byte M17 payloads in, PCM out, one codec state. A missing payload is passed as None and concealed."""

    def __init__(self, mode: int = 3200, codec: Codec2 | None = None, conceal_frames: int = 2):
        if mode not in _MODE:
            raise VoiceError("mode must be 3200 or 1600")
        self.mode, self._c = mode, _lib(codec)
        self._h = self._c.lib.codec2_create(_MODE[mode])
        self._n, self._nb = self._c.geometry(mode)
        self._last = np.zeros(SAMPLES_PER_PAYLOAD, "<i2")
        self._since_good = 0
        self.conceal_frames = conceal_frames       # repeats (each 3 dB lower) before muting; 2 x 40 ms = 80 ms
        self.concealed = 0
        self.muted = 0

    def close(self) -> None:
        if self._h:
            self._c.lib.codec2_destroy(self._h)
            self._h = None

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001
            pass

    def _dec(self, bits: bytes) -> np.ndarray:
        out = np.zeros(self._n, "<i2")
        self._c.lib.codec2_decode(self._h, out.ctypes.data_as(C.POINTER(C.c_short)), bits)
        return out

    def decode(self, payload: bytes | None) -> np.ndarray:
        """One 40 ms block (320 samples)."""
        if payload is None:
            self._since_good += 1
            if self._since_good <= self.conceal_frames:
                self.concealed += 1
                self._last = (self._last.astype(np.float64) * 0.707).astype("<i2")     # -3 dB per 40 ms
                return self._last.copy()
            self.muted += 1
            return np.zeros(SAMPLES_PER_PAYLOAD, "<i2")
        if len(payload) != PAYLOAD:
            raise VoiceError("an M17 stream payload is 16 bytes")
        self._since_good = 0
        if self.mode == 3200:
            blk = np.concatenate([self._dec(payload[:8]), self._dec(payload[8:])])
        else:
            blk = self._dec(payload[:8])
        self._last = blk
        return blk


def encode_clip(pcm: np.ndarray, mode: int = 3200) -> list[bytes]:
    e = StreamEncoder(mode)
    try:
        return e.feed(pcm) + e.flush()
    finally:
        e.close()


def decode_payloads(payloads: list[bytes | None], mode: int = 3200) -> np.ndarray:
    d = StreamDecoder(mode)
    try:
        return np.concatenate([d.decode(p) for p in payloads]) if payloads else np.zeros(0, "<i2")
    finally:
        d.close()
