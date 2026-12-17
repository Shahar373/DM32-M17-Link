# SPDX-License-Identifier: MIT
"""The gateway's M17 modem for SDR backends (Pluto, split SDR) and for the simulator's optional IQ loopback.

Nothing here is a new protocol implementation:

* TX uses the project's C core through ``m17link.core``: ``lsf_bytes`` (LSF + CRC), ``synth_packet_baseband`` /
  ``synth_stream_baseband`` (Golay, convolutional code, puncturing, interleaving, randomiser, sync, 4FSK, RRC; the
  code checked against the M17 conformance vectors in tests/conformance) and ``m17_fm_iq`` (FM to complex IQ).
  LSF TYPE values are the DM32's (sdr/m17link_sdr/synth.py ``lsf``): packet ``CAN<<7``; stream ``1|dt<<1|CAN<<7``
  with data type 2 = voice (Codec 2 3200) and 3 = voice+data (Codec 2 1600).
* RX uses the SDR receiver's decoder unchanged (``m17link_sdr.decoder.Decoder``): CRC, strict UTF-8, encrypted
  traffic dropped, duplicate filter, VD and location decoding. Voice streams, which that decoder does not turn into
  messages, are assembled here from its raw core events (LSF + stream frames).

SMS is the only text format RC1 radios show in their inbox (an M17 packet, type 0x05, UTF-8, one NUL), so text goes
out as SMS. The modem produces samples only: keying a transmitter is the backend's job, after the TX gate.
"""
from __future__ import annotations

import ctypes as C
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .base import RxFrame, SignalReport

SYMBOL_RATE = 4800
BB_RATE = 48000.0
SMS_TYPE = 0x05
PACKET_DATA_MAX = 823   # M17 packet data: type specifier + data (the CRC-16 makes 825); SMS text <= 821 bytes
DT_VOICE_3200 = 2
DT_VOICE_DATA_1600 = 3
STREAM_GAP_S = 0.6      # a stream with no frame for this long is closed (lost EoT)


def _core():
    from m17link import core
    return core


def addr(cs: str) -> int:
    cs = cs.strip().upper()
    if cs in ("@ALL", "ALL", "BROADCAST"):
        return 0xFFFFFFFFFFFF
    from m17link.bearer import encode_callsign
    return encode_callsign(cs)


def lsf(src: str, dst: str, can: int = 0, data_type: int | None = None) -> bytes:
    t = (can & 0xF) << 7
    if data_type is not None:
        t |= 1 | (data_type << 1)
    return _core().lsf_bytes(addr(dst), addr(src), t)


def sms_payload(text: str) -> bytes:
    b = text.encode("utf-8")
    if b"\x00" in b:
        raise ValueError("text contains NUL")
    if len(b) + 2 > PACKET_DATA_MAX:
        # the C core returns no symbols for an oversized packet: refuse instead of "sending" silence
        raise ValueError(f"text is {len(b)} bytes; one M17 SMS packet holds at most {PACKET_DATA_MAX - 2}")
    return bytes([SMS_TYPE]) + b + b"\x00"


FM_CHUNK = 1 << 20       # output samples per step: bounds the temporary arrays for long (voice) bursts


def fm_samples(n_bb: int, rate: float) -> int:
    return n_bb if rate == BB_RATE else int(n_bb * rate / BB_RATE)


def fm_iq(bb48: np.ndarray, rate: float, offset_hz: float, out: np.ndarray | None = None) -> np.ndarray:
    """48 kHz deviation (Hz) -> complex64 IQ at ``rate``, unit amplitude, centred at ``offset_hz``.

    Works in chunks of ``FM_CHUNK`` output samples (the oscillator phase carries over), so a 30 s voice burst at
    1 MS/s needs the output array plus a few MB, not several full-length float64 copies. ``out`` (complex64,
    ``fm_samples(len(bb48), rate)`` long) is written in place when given."""
    core = _core()
    bb = np.ascontiguousarray(bb48, dtype=np.float32)
    n = fm_samples(len(bb), rate)
    if out is None:
        out = np.empty(n, dtype=np.complex64)
    elif out.dtype != np.complex64 or len(out) != n or not out.flags.c_contiguous:
        raise ValueError("out must be a contiguous complex64 array of fm_samples(len(bb48), rate) samples")
    flat = out.view(np.float32)
    idx = np.arange(len(bb), dtype=np.float64) if rate != BB_RATE else None
    ph = C.c_double(0.0)
    for k0 in range(0, n, FM_CHUNK):
        k1 = min(n, k0 + FM_CHUNK)
        if idx is not None:
            x = np.interp(np.arange(k0, k1, dtype=np.float64) * (BB_RATE / rate), idx, bb).astype(np.float32)
        else:
            x = bb[k0:k1]
        x = np.ascontiguousarray(x)
        seg = flat[2 * k0:2 * k1]
        core.lib.m17_fm_iq(x.ctypes.data_as(C.POINTER(C.c_float)), len(x), float(rate), float(offset_hz),
                           C.byref(ph), seg.ctypes.data_as(C.POINTER(C.c_float)))
    return out


class M17Modulator:
    def __init__(self, rate: float, offset_hz: float = 0.0, can: int = 0):
        self.rate, self.offset_hz, self.can = float(rate), float(offset_hz), can

    def text_baseband(self, src: str, dst: str, text: str) -> np.ndarray:
        return np.frombuffer(_core().synth_packet_baseband(lsf(src, dst, self.can), sms_payload(text)),
                             dtype=np.float32)

    def packet_baseband(self, src: str, dst: str, type_and_data: bytes) -> np.ndarray:
        if not 1 <= len(type_and_data) <= PACKET_DATA_MAX:
            raise ValueError(f"packet data must be 1..{PACKET_DATA_MAX} bytes, not {len(type_and_data)}")
        return np.frombuffer(_core().synth_packet_baseband(lsf(src, dst, self.can), type_and_data), dtype=np.float32)

    def voice_baseband(self, src: str, dst: str, codec_frames: bytes, mode: int, data: bytes = b"") -> np.ndarray:
        """Codec 2 frames -> M17 stream. 3200: 16 codec bytes per M17 frame. 1600: 8 codec bytes + 8 data bytes."""
        if mode == 3200:
            per, dt = 16, DT_VOICE_3200
            n = -(-len(codec_frames) // per)
            pay = codec_frames.ljust(n * per, b"\x00")
        elif mode == 1600:
            per, dt = 8, DT_VOICE_DATA_1600
            n = -(-len(codec_frames) // per)
            cf = codec_frames.ljust(n * per, b"\x00")
            dd = data.ljust(n * 8, b"\x00")[: n * 8]
            pay = b"".join(cf[i * 8:(i + 1) * 8] + dd[i * 8:(i + 1) * 8] for i in range(n))
        else:
            raise ValueError(f"unsupported Codec 2 mode {mode}")
        if n == 0:
            raise ValueError("no voice frames")
        bb = _core().synth_stream_baseband(lsf(src, dst, self.can, dt), pay, n)
        return np.frombuffer(bb, dtype=np.float32)

    def baseband(self, frame_kind: str, src: str, dst: str, *, text: str = "", codec_frames: bytes = b"",
                 mode: int = 3200) -> np.ndarray:
        if frame_kind == "text":
            return self.text_baseband(src, dst, text)
        if frame_kind == "voice":
            return self.voice_baseband(src, dst, codec_frames, mode)
        raise ValueError(f"cannot modulate {frame_kind}")

    def iq(self, bb48: np.ndarray, amplitude: float = 1.0) -> np.ndarray:
        z = fm_iq(bb48, self.rate, self.offset_hz)
        return (z * np.float32(amplitude)).astype(np.complex64) if amplitude != 1.0 else z

    def text_iq(self, src: str, dst: str, text: str, amplitude: float = 1.0) -> np.ndarray:
        return self.iq(self.text_baseband(src, dst, text), amplitude)

    def voice_iq(self, src: str, dst: str, codec_frames: bytes, mode: int, amplitude: float = 1.0) -> np.ndarray:
        return self.iq(self.voice_baseband(src, dst, codec_frames, mode), amplitude)


@dataclass
class _Stream:
    src: str
    dst: str
    mode: int
    can: int
    started: float
    last: float
    frames: bytearray = field(default_factory=bytearray)
    data: bytearray = field(default_factory=bytearray)
    count: int = 0
    level_dbfs: float | None = None


class M17Demodulator:
    """IQ in, :class:`RxFrame` out (through ``on_frame``). Wraps the SDR receiver's decoder."""

    def __init__(self, rate: float, offset_hz: float, on_frame: Callable[[RxFrame], None], *,
                 label: str = "LIVE", frequency_hz: float | None = None, simulated: bool = False):
        from m17link_sdr.decoder import Decoder
        self.on_frame = on_frame
        self.simulated = simulated
        self.rate = rate
        self.dec = Decoder(rate, offset_hz, label=label, frequency_hz=frequency_hz, on_message=self._msg,
                           on_event=self._event, on_location=self._loc)
        self._lsf: dict | None = None
        self._stream: _Stream | None = None
        self.voice_streams = 0
        self.blanked_samples = 0
        # the core reports each frame's carrier offset (discriminator DC, Hz). A running median of recent good frames
        # tells the operator how far a received station is off frequency: measurement only, never applied.
        self._offsets: deque[float] = deque(maxlen=64)

    # the decoder's callbacks ----------------------------------------------------------------------------------
    def _sig(self, level, above) -> SignalReport:
        return SignalReport(level_dbfs=None if level is None else round(float(level), 1),
                            above_floor_db=None if above is None else round(float(above), 1))

    def _msg(self, m) -> None:
        if m.kind == "vd_stream":
            return                         # VD text inside a 1600 stream: delivered with the voice (data half)
        if m.vd_id is not None and m.kind == "vd_packet":
            self.on_frame(RxFrame("text", m.src, m.dst, text=m.text, vd_id=m.vd_id,
                                  payload=bytes.fromhex(m.payload_hex or ""),
                                  signal=self._sig(m.level_dbfs, m.above_floor_db), rx_time=m.t_wall, can=m.can,
                                  simulated=self.simulated, raw_id=m.id))
            return
        self.on_frame(RxFrame("text", m.src, m.dst, text=m.text, payload=bytes.fromhex(m.payload_hex or ""),
                              signal=self._sig(m.level_dbfs, m.above_floor_db), rx_time=m.t_wall, can=m.can,
                              simulated=self.simulated, raw_id=m.id))

    def _loc(self, r) -> None:
        loc = dict(r.location)
        self.on_frame(RxFrame("location", r.src, location=loc | {"protocol": r.protocol, "kind": r.kind},
                              vd_id=r.vd_id, signal=self._sig(r.level_dbfs, None), rx_time=r.t_wall,
                              simulated=self.simulated, raw_id=r.id))

    def _event(self, d: dict) -> None:
        ev = d.get("event")
        now = time.time()
        if ev in ("lsf", "stream", "packet_frame") and d.get("offset") is not None and (ev != "lsf" or d.get("crc_ok")):
            self._offsets.append(float(d["offset"]))
        if ev == "lsf" and d.get("crc_ok"):
            from m17link_sdr.decoder import lsf_fields
            f = lsf_fields(bytes.fromhex(d["lsf"]))
            self._lsf = f | {"at": now}
            if f["stream"] and f["data_type"] in (DT_VOICE_3200, DT_VOICE_DATA_1600) and f["encryption"] == 0:
                if self._stream is not None:
                    self._close_stream()
                self._stream = _Stream(f["src"], f["dst"], 3200 if f["data_type"] == DT_VOICE_3200 else 1600,
                                       f["can"], now, now)
        elif ev == "stream":
            s = self._stream
            if s is None:
                return
            pay = bytes.fromhex(d.get("payload", ""))
            if s.mode == 3200:
                s.frames += pay
            else:
                s.frames += pay[:8]
                s.data += pay[8:16]
            s.count += 1
            s.last = now
            if d.get("eos"):
                self._close_stream()
        elif ev in ("eot", "lost") and self._stream is not None:
            self._close_stream()

    def _close_stream(self) -> None:
        s, self._stream = self._stream, None
        if s is None or s.count < 3:       # a fragment shorter than 120 ms is not a voice message
            return
        self.voice_streams += 1
        self.on_frame(RxFrame("voice", s.src, s.dst, voice_frames=bytes(s.frames), voice_mode=s.mode,
                              payload=bytes(s.data), signal=SignalReport(),
                              rx_time=s.started, can=s.can, simulated=self.simulated,
                              raw_id=f"voice:{s.src}:{int(s.started * 1000)}"))

    # feeding ------------------------------------------------------------------------------------------------
    def feed(self, z: np.ndarray) -> None:
        self.dec.feed(z)
        s = self._stream
        if s is not None and time.time() - s.last > STREAM_GAP_S:
            self._close_stream()

    def blank(self, n: int) -> None:
        """Half duplex: while our own transmitter is on, the receiver gets silence instead of our own signal."""
        self.blanked_samples += n
        self.dec.discontinuity("tx") if hasattr(self.dec, "discontinuity") else None

    def flush(self) -> None:
        self.dec.flush()
        if self._stream is not None:
            self._close_stream()

    def counters(self) -> dict:
        try:
            c = dict(self.dec.counters())
        except Exception:  # noqa: BLE001
            c = {}
        c["voice_streams"] = self.voice_streams
        c["blanked_samples"] = self.blanked_samples
        if self._offsets:
            c["carrier_offset_hz"] = round(float(np.median(self._offsets)), 0)
            c["carrier_offset_frames"] = len(self._offsets)
        return c

    def close(self) -> None:
        try:
            self.dec.close()
        except Exception:  # noqa: BLE001
            pass
