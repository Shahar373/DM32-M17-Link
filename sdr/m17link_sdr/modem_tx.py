# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""M17 transmit IQ, as samples only: this module never opens a device or keys a transmitter.

The frames, symbols and the RRC/FM modulation come from the M17Link C core unchanged (``core.synth_*_baseband``,
``m17_fm_iq``; the core's encoder is cross-checked bit for bit against m17ref.py). What this module adds is the
burst shape around them, measured with waveform.py (SYNTHETIC, sdr/docs/TX_WAVEFORM.md):

* ``ramp_ms``: a raised-cosine amplitude ramp at the start and end of the carrier. Without it the carrier steps from
  zero to full amplitude, which spreads energy far outside the channel (key clicks). The ramp sits on the padding,
  not on the preamble.
* ``pad_s``: silence before and after (the gateway pads 50 ms); the ramp grows out of it.
* ``backoff_db``: the peak level relative to full scale (the FM envelope is constant, so peak = RMS).
* a refusal above ``max_airtime_s`` and for empty or oversized payloads.

Frequency: ``offset_hz`` places the signal in the IQ band. A per-device transmitter correction belongs to the LO
(calibration.apply_profile); ``software_shift_hz`` exists only for devices without LO control and must not be used
together with an LO correction (the caller records which one it applied).
"""
from __future__ import annotations

import ctypes as C
import dataclasses

import numpy as np

from . import synth

SMS_TYPE = 0x05
PACKET_DATA_MAX = 823
BB_RATE = 48_000.0


class TxRefused(ValueError):
    pass


@dataclasses.dataclass
class TxBurst:
    iq: np.ndarray                 # complex64, |z| <= 10^(-backoff/20)
    rate: float
    airtime_s: float               # carrier on, padding excluded
    total_s: float
    kind: str
    frames: int
    meta: dict


def _fm(dev48: np.ndarray, rate: float, offset_hz: float) -> np.ndarray:
    from m17link import core
    if rate != BB_RATE:
        t_out = np.arange(int(len(dev48) * rate / BB_RATE)) / rate
        x = np.interp(t_out, np.arange(len(dev48)) / BB_RATE, dev48).astype(np.float32)
    else:
        x = np.asarray(dev48, np.float32)
    x = np.ascontiguousarray(x)
    out = np.empty(2 * len(x), np.float32)
    ph = C.c_double(0.0)
    core.lib.m17_fm_iq(x.ctypes.data_as(C.POINTER(C.c_float)), len(x), float(rate), float(offset_hz), C.byref(ph),
                       out.ctypes.data_as(C.POINTER(C.c_float)))
    return out.view(np.complex64)


def shape(z: np.ndarray, rate: float, *, ramp_ms: float = 2.0, pad_s: float = 0.05, backoff_db: float = 1.0,
          software_shift_hz: float = 0.0) -> np.ndarray:
    """Pad, ramp and scale one carrier burst."""
    z = np.asarray(z, np.complex64).copy()
    nr = int(round(ramp_ms * 1e-3 * rate))
    if nr > 0:
        w = (0.5 - 0.5 * np.cos(np.pi * (np.arange(nr) + 0.5) / nr)).astype(np.float32)
        # extend the carrier into the padding by the ramp length so the preamble keeps its full amplitude
        lead = z[:1] * np.exp(-1j * np.angle(z[1] / z[0]) * np.arange(nr, 0, -1)).astype(np.complex64) \
            if len(z) > 1 else np.zeros(nr, np.complex64)
        tail = z[-1:] * np.exp(1j * np.angle(z[-1] / z[-2]) * np.arange(1, nr + 1)).astype(np.complex64) \
            if len(z) > 1 else np.zeros(nr, np.complex64)
        z = np.concatenate([lead * w, z, tail * w[::-1]])
    if software_shift_hz:
        z = z * np.exp(2j * np.pi * software_shift_hz * np.arange(len(z)) / rate).astype(np.complex64)
    pad = np.zeros(int(pad_s * rate), np.complex64)
    z = np.concatenate([pad, z, pad]) * np.float32(10 ** (-backoff_db / 20))
    return z.astype(np.complex64)


class M17Transmitter:
    """Builds TxBurst objects for text (SMS), raw packets and voice streams."""

    def __init__(self, rate: float, offset_hz: float = 0.0, *, can: int = 0, ramp_ms: float = 2.0,
                 pad_s: float = 0.05, backoff_db: float = 1.0, max_airtime_s: float = 10.5):
        if rate < BB_RATE:
            raise ValueError("rate below 48000 S/s")
        if abs(offset_hz) + 10_000 > rate / 2:
            raise ValueError("offset leaves no room for the M17 channel")
        self.rate, self.offset, self.can = float(rate), float(offset_hz), can
        self.ramp_ms, self.pad_s, self.backoff_db, self.max_airtime = ramp_ms, pad_s, backoff_db, max_airtime_s

    def _burst(self, dev48: np.ndarray, kind: str, frames: int, meta: dict) -> TxBurst:
        air = len(dev48) / BB_RATE
        if air > self.max_airtime:
            raise TxRefused(f"{air:.2f} s of airtime exceeds the {self.max_airtime:.1f} s limit")
        z = shape(_fm(dev48, self.rate, self.offset), self.rate, ramp_ms=self.ramp_ms, pad_s=self.pad_s,
                  backoff_db=self.backoff_db)
        peak = float(np.max(np.abs(z))) if len(z) else 0.0
        if peak > 1.0 + 1e-6:
            raise TxRefused("peak above full scale")
        return TxBurst(z, self.rate, round(air, 4), round(len(z) / self.rate, 4), kind, frames,
                       meta | {"peak": round(peak, 4), "ramp_ms": self.ramp_ms, "pad_s": self.pad_s,
                               "backoff_db": self.backoff_db, "offset_hz": self.offset, "label": "SYNTHETIC samples"})

    def sms(self, src: str, dst: str, text: str) -> TxBurst:
        from m17link import core
        b = text.encode("utf-8")
        if not b or b"\x00" in b:
            raise TxRefused("empty text or text with NUL")
        if len(b) + 2 > PACKET_DATA_MAX:
            raise TxRefused(f"{len(b)} bytes: one M17 SMS holds at most {PACKET_DATA_MAX - 2}")
        data = bytes([SMS_TYPE]) + b + b"\x00"
        bb = np.frombuffer(core.synth_packet_baseband(synth.lsf(src, dst, self.can), data), np.float32).copy()
        return self._burst(bb, "sms", -(-(len(data) + 2) // 25), {"src": src, "dst": dst, "bytes": len(b)})

    def packet(self, src: str, dst: str, type_and_data: bytes) -> TxBurst:
        from m17link import core
        if not 1 <= len(type_and_data) <= PACKET_DATA_MAX:
            raise TxRefused(f"packet data must be 1..{PACKET_DATA_MAX} bytes")
        bb = np.frombuffer(core.synth_packet_baseband(synth.lsf(src, dst, self.can), type_and_data),
                           np.float32).copy()
        return self._burst(bb, "packet", -(-(len(type_and_data) + 2) // 25), {"src": src, "dst": dst})

    def voice(self, src: str, dst: str, codec: bytes, mode: int) -> TxBurst:
        from m17link import core
        from .voice import DT_VOICE_1600, DT_VOICE_3200, frame_payloads
        if not codec:
            raise TxRefused("no voice frames")
        pays = frame_payloads(codec, mode)
        dt = DT_VOICE_3200 if mode == 3200 else DT_VOICE_1600
        bb = np.frombuffer(core.synth_stream_baseband(synth.lsf(src, dst, self.can, stream_type=dt), b"".join(pays),
                                                      len(pays)), np.float32).copy()
        return self._burst(bb, "voice", len(pays), {"src": src, "dst": dst, "mode": mode})
