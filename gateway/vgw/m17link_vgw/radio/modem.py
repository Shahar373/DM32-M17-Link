# SPDX-License-Identifier: MIT
"""The gateway's M17 modem for SDR backends (Pluto, split SDR) and for the simulator's optional IQ loopback.

Nothing here is a new protocol implementation:

* TX uses the project's C core through ``m17link.core``: ``lsf_bytes`` (LSF + CRC), ``synth_packet_baseband`` /
  ``synth_stream_baseband`` (Golay, convolutional code, puncturing, interleaving, randomiser, sync, 4FSK, RRC; the
  code checked against the M17 conformance vectors in tests/conformance) and ``m17_fm_iq`` (FM to complex IQ).
  LSF TYPE values are the DM32's (sdr/m17link_sdr/synth.py ``lsf``): packet ``CAN<<7``; stream ``1|dt<<1|CAN<<7``
  with data type 2 = voice (Codec 2 3200) and 3 = voice+data (Codec 2 1600).
* RX uses the SDR session's receiver, never a copy of it (gateway/docs/integration/SDR_INTEGRATION.md):

  - ``[radio] receiver = "modem"`` (opt-in, contract v1.1) with ``m17link_sdr`` 0.5 or later (PR #27):
    ``modem_rx.ModemReceiver`` (AFC ±8 kHz, 6 kHz channel filter, the
    same decoder inside), ``voice.VoiceAssembler`` (frames placed by frame number, losses concealed, untrusted frames
    kept out), ``activity.ActivityDetector`` (listen before talk: UNKNOWN, IDLE, ENERGY, M17, OTHER) and
    ``telemetry.signal_report`` (an estimated SNR; RSSI stays empty without calibration);
  - ``[radio] receiver = "baseline"`` (the default), an older ``m17link_sdr``, or after a RECEIVER_FALLBACK:
    ``decoder.Decoder``, the voice assembly below and the decoder's carrier flag. ``receiver_selection`` in the
    counters says what was requested and what runs.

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

from .base import ChannelState, RxFrame, SignalReport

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


def telemetry_vd(frame) -> bytes:
    """The VD message of a return ``telemetry`` frame, checked again at the backend: one intact D1 (type 2, 12 bytes), DT1
    (type 9) or GWS1 (type 10) message with flags 0 (no ACK request), for exactly one station. Raises ValueError."""
    from m17link import vdata
    from m17link.telemetry import devtel, gws1, locv2d
    b = bytes(frame.payload)
    size = {vdata.LOCATION: locv2d.LEN, devtel.VD_TYPE_PROPOSED: devtel.LEN, gws1.VD_TYPE_PROPOSED: gws1.LEN}
    if len(b) < 8 or b[0] != vdata.MAGIC or size.get(b[1]) != b[5] or len(b) != b[5] + 8:
        raise ValueError("not a D1, DT1 or GWS1 message")
    if b[2] != 0:
        raise ValueError("return telemetry carries no flags (no ACK request)")
    if vdata.crc16(b[:-2]) != int.from_bytes(b[-2:], "big"):
        raise ValueError("bad VD checksum")
    if not frame.dst or addr(frame.dst) >= 0xEE6B28000000 or frame.dst.upper() == frame.src.upper():
        raise ValueError("return telemetry goes to one station, never to a broadcast address")
    return b


def vd_raw(frame) -> bytes | None:
    """The VD message (M17LINK_VD.md, VD v1 unchanged) a frame carries, or None for a plain SMS / voice frame.

    * ``text`` with ``vd_id``: a VD text with the gateway-chosen id, ``DST`` = the addressed station and ``ACKREQ`` when the
      frame asks for a receipt (never for a broadcast);
    * ``ack`` (``vd_id`` = the id acknowledged, ``payload[0]`` = result 0 ok / 1 duplicate / 2 rejected): a VD type 6
      receipt addressed to the sender. Its own id is derived from the acknowledged id (idempotent, never filtered).
    Interface R-TX-1 (docs/integration/RELIABLE_GATEWAY_SIDE.md section 6)."""
    if frame.kind == "telemetry":
        return telemetry_vd(frame)
    if frame.vd_id is None:
        if frame.kind == "ack":
            raise ValueError("an acknowledgement frame needs the wire id it acknowledges")
        return None
    from m17link import vdata
    from m17link.bearer import encode_callsign
    if frame.dst.startswith("@"):
        raise ValueError("a VD receipt or receipt request is never sent to a broadcast address")
    dst = encode_callsign(frame.dst)
    if frame.kind == "text":
        return vdata.Message.text(frame.text or "", id=frame.vd_id, dst=dst, ack=bool(frame.ackreq)).encode()
    if frame.kind == "ack":
        res = frame.payload[0] if frame.payload else vdata.ACK_OK
        return vdata.Message.ack(frame.vd_id, res, id=(frame.vd_id ^ 0x8000) or 1, dst=dst).encode()
    return None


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


TX_RAMP_MS = 2.0


def sdr_tx_shape():
    """``m17link_sdr.modem_tx.shape`` when this m17link_sdr has it (0.5+), else None."""
    try:
        from m17link_sdr.modem_tx import shape
    except ImportError:
        return None
    return shape


def ramp_burst(out: np.ndarray, start: int, n: int, rate: float, *, ramp_ms: float = TX_RAMP_MS) -> str:
    """Give the carrier in ``out[start:start+n]`` raised-cosine edges, in place (SDR handoff G5).

    The ramps are computed by the SDR session's ``modem_tx.shape`` (not re-implemented here) on two-sample slices
    at each end of the carrier, so no full-length copy is made, and written into the silence on either side of the
    carrier: the preamble keeps its full amplitude and the burst keeps its length. The level is unchanged (shape is
    called with back-off 0; the caller scales the whole burst as before). Returns how the edges were made:
    ``"shape"`` (m17link_sdr ramp), or ``"step"`` when that m17link_sdr has no shape() or there is no room."""
    shape = sdr_tx_shape()
    nr = int(round(ramp_ms * 1e-3 * rate))
    if shape is None or nr <= 0 or n < 2 or start < nr or len(out) - (start + n) < nr:
        return "step"
    head = shape(out[start:start + 2], rate, ramp_ms=ramp_ms, pad_s=0.0, backoff_db=0.0)
    tail = shape(out[start + n - 2:start + n], rate, ramp_ms=ramp_ms, pad_s=0.0, backoff_db=0.0)
    out[start - nr:start] = head[:nr]
    out[start + n:start + n + nr] = tail[-nr:]
    return "shape"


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

    def vd_baseband(self, src: str, dst: str, vd: bytes) -> np.ndarray:
        """A VD message as one M17 packet of type 0x00 (RAW)."""
        return self.packet_baseband(src, dst, b"\x00" + vd)

    def frame_baseband(self, frame) -> np.ndarray:
        """Any gateway frame (text, VD text, receipt, voice) -> 48 kHz baseband. The one place that decides the carriage."""
        vd = vd_raw(frame)
        if frame.kind in ("text", "ack", "telemetry") and vd is not None:
            return self.vd_baseband(frame.src, frame.dst, vd)
        return self.baseband(frame.kind, frame.src, frame.dst, text=frame.text or "",
                             codec_frames=frame.voice_frames or b"", mode=frame.voice_mode or 3200)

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


def sdr_modem_parts():
    """The SDR session's receiver components when this ``m17link_sdr`` has them (0.5+), else None."""
    try:
        from m17link_sdr import telemetry as sdr_telemetry
        from m17link_sdr.activity import UNKNOWN, ActivityDetector
        from m17link_sdr.modem_rx import ModemReceiver
        from m17link_sdr.voice import VoiceAssembler
    except ImportError:
        return None
    return {"ModemReceiver": ModemReceiver, "ActivityDetector": ActivityDetector, "VoiceAssembler": VoiceAssembler,
            "telemetry": sdr_telemetry, "UNKNOWN": UNKNOWN}


def sdr_version() -> str:
    try:
        import m17link_sdr
        return str(getattr(m17link_sdr, "__version__", "unknown"))
    except ImportError:
        return "missing"


RECEIVERS = ("baseline", "modem")


def physical_reliable_capability(cfg, tx_ok: bool, dem) -> tuple[str, str]:
    """(``reliable_owner``, reason) of a physical SDR backend. "gateway" only when ALL of: the operator allowed it
    (``messaging.reliable.allow_physical``, off by default: no VD/ACKREQ frame has been validated on the air), the
    transmit side is open, and the receiver hands over VD receipts (R-SDR-1). Otherwise "none": plain SMS."""
    if not cfg.messaging.reliable.allow_physical:
        return "none", "messaging.reliable.allow_physical is false (no acknowledged exchange has been validated on the air)"
    if not tx_ok:
        return "none", "the transmit side is not open"
    if dem is None or not getattr(dem, "ack_rx_supported", False):
        return "none", "the receiver cannot hand over VD receipts (R-SDR-1: m17link_sdr's ModemReceiver has no on_ack)"
    return "gateway", ""


def receiver_fallback(ev: dict) -> None:
    """Default ``on_fallback`` of the backends: one WARNING line with the contract's RECEIVER_FALLBACK fields."""
    import logging
    logging.getLogger("m17link_vgw.radio").warning(
        "RECEIVER_FALLBACK requested=%s active=%s offset_hz=%s reason=%s", ev.get("requested"), ev.get("active"),
        ev.get("offset_hz"), ev.get("reason"))


class M17Demodulator:
    """IQ in, :class:`RxFrame` out (through ``on_frame``), and the channel's occupancy for listen before talk.

    Receiver selection follows the SDR integration contract v1.1 (sdr/docs/GATEWAY_INTEGRATION_CONTRACT.md 2a):
    ``baseline`` (``decoder.Decoder``) is the default; ``modem`` (``modem_rx.ModemReceiver``) is opt-in until the
    physical checks SDR-PL-01..05 pass. If the modem receiver cannot be built, or its ``feed()`` raises, the gateway
    builds a ``Decoder`` with the same arguments, feeds it the same block again and records one RECEIVER_FALLBACK
    (``on_fallback`` is called with it). It never falls back the other way."""

    def __init__(self, rate: float, offset_hz: float, on_frame: Callable[[RxFrame], None], *,
                 label: str = "LIVE", frequency_hz: float | None = None, simulated: bool = False,
                 conceal: str = "repeat_then_mute", receiver: str = "baseline",
                 on_fallback: Callable[[dict], None] | None = None, floor_estimator: str = "default",
                 vd_repeats: str = "suppress", max_call_s: float | None = None):
        if receiver not in RECEIVERS:
            raise ValueError(f"receiver must be one of {RECEIVERS}, not {receiver!r}")
        self.on_frame = on_frame
        self.on_fallback = on_fallback
        self.simulated = simulated
        self.rate = rate
        self.offset_hz = offset_hz
        self.conceal = conceal
        self._kw = dict(label=label, frequency_hz=frequency_hz, on_message=self._msg, on_event=self._event,
                        on_location=self._loc)
        self.vd_repeats_requested = vd_repeats     # "report": a text heard again is delivered (vd_repeat) so it is acknowledged again
        self.vd_repeats_active = "suppress"
        self.ack_rx_supported = False         # the active receiver hands over VD receipts (R-SDR-1)
        self.rc23_rx_supported = False        # RC2.3 C3: the active receiver hands over raw v1 / D1 / DT1 (on_rc23)
        self.acks_heard = 0
        self._lsf: dict | None = None
        self._stream: _Stream | None = None
        self.voice_streams = 0
        self.max_call_s = max_call_s
        self.on_live = lambda kind, **k: None         # the call's audio while it is received (modem receiver only)
        self.call: dict | None = None                 # the voice call being received now (modem receiver only)
        self.last_call: dict | None = None
        self.blanked_samples = 0
        self._last_feed: float | None = None          # wall time of the last IQ block (legacy channel age)
        # the received station's carrier offset from the channel, per good frame: with the AFC this is the applied
        # correction + the decoder's residual ('offset_total_hz'), not the residual alone. Measurement only.
        self._offsets: deque[float] = deque(maxlen=64)
        self.voice_stats: deque[dict] = deque(maxlen=16)
        self.receiver_requested = receiver
        self.floor_estimator_requested = floor_estimator
        self.floor_estimator_note = ""
        self.gain_notifications = 0
        self.fallbacks = 0
        self.last_fallback: dict | None = None
        self._parts = None
        self.rx = self.voice = self.activity = None
        if receiver == "modem":
            parts = sdr_modem_parts()
            if parts is None:
                self._fallback("init: this m17link_sdr has no modem_rx.ModemReceiver")
            else:
                try:
                    self._parts = parts
                    extra = {}
                    if floor_estimator != "default":
                        import inspect
                        try:
                            ok = "floor_estimator" in inspect.signature(parts["ModemReceiver"]).parameters
                        except (TypeError, ValueError):
                            ok = False
                        if ok:
                            extra["floor_estimator"] = floor_estimator
                        else:
                            self.floor_estimator_note = (f"floor_estimator={floor_estimator!r} requested, but this "
                                                         "m17link_sdr's ModemReceiver has no such parameter: ignored")
                    extra |= self._reliable_kw(parts["ModemReceiver"])
                    self.rx = parts["ModemReceiver"](rate, offset_hz, **self._kw, **extra)
                    self.voice = parts["VoiceAssembler"](on_stream=self._voice_done,
                                                         clock=lambda: self.rx.n_out / self.rx.rate,
                                                         on_start=self._call_start, max_s=max_call_s)
                    self.activity = parts["ActivityDetector"](rate).attach(self.rx)
                    self.dec = self.rx
                except Exception as e:  # noqa: BLE001 - any failure falls back
                    self._parts = None
                    self.ack_rx_supported = self.rc23_rx_supported = False
                    self.rx = self.voice = self.activity = None
                    self._fallback(f"init: {e!r}")
        if self._parts is None:
            self._make_baseline()

    def _reliable_kw(self, cls) -> dict:
        """R-SDR-1 (m17link_sdr contract v1.4): ``on_ack`` (a standalone VD ACK, type 6) and ``vd_repeats="report"`` are
        keyword arguments of ``decoder.Decoder``; ``ModemReceiver`` passes unknown keywords on to it. Feature detection
        only: an SDR without them leaves the receipts unsupported (``ack_rx_supported`` False) and changes nothing."""
        import inspect
        want = {}
        try:
            names = set(inspect.signature(cls).parameters)
            var_kw = any(p.kind is p.VAR_KEYWORD for p in inspect.signature(cls).parameters.values())
            if var_kw:                               # ModemReceiver(**decoder_kw): look at the Decoder it builds
                from m17link_sdr.decoder import Decoder
                names |= set(inspect.signature(Decoder).parameters)
        except (TypeError, ValueError, ImportError):
            names = set()
        self.ack_rx_supported = "on_ack" in names
        self.rc23_rx_supported = "on_rc23" in names
        if self.rc23_rx_supported:
            want["on_rc23"] = self._rc23             # RC2.3 C3: raw v1 / D1 / DT1 with the LSF destination
        self.vd_repeats_active = "suppress"
        if self.ack_rx_supported:
            want["on_ack"] = self._ack
            if self.vd_repeats_requested == "report" and "vd_repeats" in names:
                want["vd_repeats"] = "report"
                self.vd_repeats_active = "report"
        return want

    def _make_baseline(self) -> None:
        from m17link_sdr.decoder import Decoder
        self._parts = None
        self.ack_rx_supported = self.rc23_rx_supported = False
        self.rx = self.voice = self.activity = None
        self.dec = Decoder(self.rate, self.offset_hz, **self._kw, **self._reliable_kw(Decoder))

    def _fallback(self, reason: str) -> None:
        self.fallbacks += 1
        self.last_fallback = {"event": "RECEIVER_FALLBACK", "requested": self.receiver_requested,
                              "active": "baseline", "reason": reason[:300], "offset_hz": self.offset_hz,
                              "t": time.time()}
        if self.on_fallback is not None:
            try:
                self.on_fallback(dict(self.last_fallback))
            except Exception:  # noqa: BLE001
                pass

    @property
    def receiver_active(self) -> str:
        return "modem" if self._parts is not None else "baseline"

    @property
    def receiver(self) -> str:
        if self._parts is not None:
            return f"ModemReceiver (m17link_sdr {sdr_version()})"
        return f"Decoder (m17link_sdr {sdr_version()}; no AFC, carrier flag for channel busy)"

    def receiver_status(self) -> dict:
        """The contract's status shape: requested, active, fallbacks, last_fallback (plus the receiver's name)."""
        d = {"requested": self.receiver_requested, "active": self.receiver_active, "fallbacks": self.fallbacks,
             "last_fallback": self.last_fallback, "name": self.receiver}
        if self.floor_estimator_requested != "default" or self.floor_estimator_note:
            d["floor_estimator"] = {"requested": self.floor_estimator_requested,
                                    "active": (self.rx.m.get("floor_estimator") if self.rx is not None else None),
                                    "note": self.floor_estimator_note}
        return d

    def notify_gain_change(self) -> None:
        """Call right after any RX gain or gain-mode write (SDR session request): the modem receiver then relearns its
        noise floor and reads the channel UNKNOWN (no transmission) for a moment. A no-op for the baseline decoder or an
        m17link_sdr without the method."""
        rx = self.rx
        fn = getattr(rx, "notify_gain_change", None) if rx is not None else None
        if fn is not None:
            try:
                fn()
                self.gain_notifications += 1
            except Exception:  # noqa: BLE001
                pass

    @property
    def modem(self) -> bool:
        return self._parts is not None

    # the decoder's callbacks ----------------------------------------------------------------------------------
    def _sig(self, level, above) -> SignalReport:
        if self._parts:
            r = self._parts["telemetry"].signal_report(self.rx)
            return SignalReport(level_dbfs=_r1(r.get("level_dbfs") if level is None else level),
                                snr_db=_r1(r.get("snr_db")),
                                above_floor_db=_r1(r.get("above_floor_db") if above is None else above))
        return SignalReport(level_dbfs=_r1(level), above_floor_db=_r1(above))

    def _msg(self, m) -> None:
        if m.kind == "vd_stream" and not self._parts:
            return                         # legacy path: VD text inside a 1600 stream goes with the voice (data half)
        # SDR path: the assembler returns Codec 2 bits only, so VD text riding on a 1600 stream is a text message
        if m.vd_id is not None and m.kind == "vd_packet":
            # contract v1.4: the VD DST (who the text is for) replaces the LSF destination for addressing, the message's own
            # CRC-16 is the duplicate key, and vd_repeat says that the same text was heard in an earlier transmission
            self.on_frame(RxFrame("text", m.src, getattr(m, "vd_dst", None) or m.dst, text=m.text, vd_id=m.vd_id,
                                  ackreq=bool(getattr(m, "vd_ack_requested", False)),
                                  text_crc=getattr(m, "vd_crc", None), vd_repeat=bool(getattr(m, "vd_repeat", False)),
                                  payload=bytes.fromhex(m.payload_hex or ""),
                                  signal=self._sig(m.level_dbfs, m.above_floor_db), rx_time=m.t_wall, can=m.can,
                                  simulated=self.simulated, raw_id=m.id))
            return
        self.on_frame(RxFrame("text", m.src, m.dst, text=m.text, payload=bytes.fromhex(m.payload_hex or ""),
                              signal=self._sig(m.level_dbfs, m.above_floor_db), rx_time=m.t_wall, can=m.can,
                              simulated=self.simulated, raw_id=m.id))

    def _ack(self, a) -> None:
        """A VD receipt (type 6) decoded by the receiver (interface R-SDR-1): ``a.src``, ``a.dst``, ``a.acked_id`` (u16),
        ``a.result`` (0/1/2). It is handed over as an ``ack`` frame with ``ack_for`` = the id acknowledged; the Gateway
        matches it to a message it sent to that station with that id, and ignores anything else."""
        self.acks_heard += 1
        # the station being acknowledged is the ACK's VD DST (the LSF destination when the sender set none)
        self.on_frame(RxFrame("ack", a.src, getattr(a, "vd_dst", None) or a.dst, ack_for=int(a.acked_id), ack_result=int(a.result),
                              vd_id=getattr(a, "wire_id", None), text_crc=getattr(a, "crc", None),
                              ack_duplicate=bool(getattr(a, "duplicate", False)),
                              signal=self._sig(getattr(a, "level_dbfs", None), getattr(a, "above_floor_db", None)),
                              rx_time=getattr(a, "t_wall", None) or time.time(), simulated=self.simulated,
                              raw_id=getattr(a, "id", "") or f"vdack:{a.src}:{a.acked_id}:{self.acks_heard}"))

    def _loc(self, r) -> None:
        loc = dict(r.location)
        self.on_frame(RxFrame("location", r.src, location=loc | {"protocol": r.protocol, "kind": r.kind},
                              vd_id=r.vd_id, signal=self._sig(r.level_dbfs, None), rx_time=r.t_wall,
                              simulated=self.simulated, raw_id=r.id))

    def _rc23(self, r) -> None:
        """RC2.3 C3: a raw v1 / D1 / DT1 VD packet with its LSF source and destination (``m17link_sdr.decoder.Rc23Raw``).
        Validated by the Gateway's rc23 receiver. The signal is this transmission's level (dBFS) and SNR, not dBm."""
        self.on_frame(RxFrame("rc23", r.src, r.dst, payload=bytes(r.raw), signal=self._sig(r.level_dbfs, None),
                              rx_time=r.t_wall, simulated=self.simulated,
                              raw_id=f"sdr-rc23:{r.src}:{r.raw.hex()}:{r.t_wall:.3f}"))

    def _event(self, d: dict) -> None:
        ev = d.get("event")
        if ev in ("lsf", "stream", "packet_frame") and d.get("offset") is not None and (ev != "lsf" or d.get("crc_ok")):
            # G2: behind the AFC 'offset' is only the residual; 'offset_total_hz' is the station's real offset
            self._offsets.append(float(d.get("offset_total_hz", d["offset"])))
        if self.voice is not None:
            self.voice.event(d)
            if ev == "stream" and self.call is not None and d.get("payload") and d.get("trusted"):
                self._live_frame(d)
            return
        self._legacy_voice(d)

    # voice, SDR path (G3) -----------------------------------------------------------------------------------------
    def _live_frame(self, d: dict) -> None:
        """One 40 ms unit for listeners; up to 5 skipped frame numbers are reported as lost units, so the timing holds."""
        c, fn = self.call, d.get("fn")
        if isinstance(fn, int):
            fn &= 0x7FFF
            skipped = 0 if c.get("fn") is None else ((fn - c["fn"]) & 0x7FFF) - 1
            if skipped < 0:
                return                                   # the same number again
            for _ in range(min(skipped, 5)):
                self.on_live("frame", data=None)
            c["fn"] = fn
        self.on_live("frame", data=bytes.fromhex(d["payload"])[:16 if c["mode"] == 3200 else 8])

    def _call_start(self, s) -> None:
        self.call = {"src": s.src, "dst": s.dst, "can": s.can, "mode": s.mode, "started": s.started_wall}
        self.on_live("start", src=s.src, dst=s.dst, can=s.can, codec=f"codec2_{s.mode}", simulated=self.simulated)

    def _voice_done(self, s) -> None:
        codec, fill = s.codec_bytes(self.conceal)
        st = s.stats()
        self.last_call = (self.call or {}) | {"ended": time.time(), "duration_s": st["duration_s"],
                                              "end_reason": st["end_reason"]}
        if self.call is not None:
            self.on_live("end", why=str(st["end_reason"]))
        self.call = None
        self.voice_stats.append(st)
        self.voice_streams += 1
        sig = self._sig(None, None)
        self.on_frame(RxFrame("voice", s.src, s.dst, voice_frames=codec, voice_mode=s.mode, signal=sig, voice_rx=dict(st),
                              rx_time=s.started_wall, can=s.can, simulated=self.simulated,
                              raw_id=f"voice:{s.src}:{int(s.started_wall * 1000)}"))

    # voice, legacy path (m17link_sdr < 0.5) ------------------------------------------------------------------------
    def _legacy_voice(self, d: dict) -> None:
        ev = d.get("event")
        now = time.time()
        if ev == "lsf" and d.get("crc_ok"):
            from m17link_sdr.decoder import lsf_fields
            f = lsf_fields(bytes.fromhex(d["lsf"]))
            self._lsf = f | {"at": now}
            if f["stream"] and f["data_type"] in (DT_VOICE_3200, DT_VOICE_DATA_1600) and f["encryption"] == 0:
                if self._stream is not None:
                    self._close_stream()
                self._stream = _Stream(f["src"], f["dst"], 3200 if f["data_type"] == DT_VOICE_3200 else 1600,
                                       f["can"], now, now)
                self.on_live("start", src=f["src"], dst=f["dst"], can=f["can"], codec=f"codec2_{self._stream.mode}", simulated=self.simulated)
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
            self.on_live("frame", data=pay[:16 if s.mode == 3200 else 8] or None)
            if d.get("eos") or (self.max_call_s and s.count * 0.04 >= self.max_call_s):
                self._close_stream()
        elif ev in ("eot", "lost") and self._stream is not None:
            self._close_stream()

    def _close_stream(self) -> None:
        s, self._stream = self._stream, None
        if s is not None:
            self.on_live("end", why="end")
        if s is None or s.count < 3:       # a fragment shorter than 120 ms is not a voice message
            return
        self.voice_streams += 1
        self.on_frame(RxFrame("voice", s.src, s.dst, voice_frames=bytes(s.frames), voice_mode=s.mode,
                              payload=bytes(s.data), signal=SignalReport(),
                              rx_time=s.started, can=s.can, simulated=self.simulated,
                              raw_id=f"voice:{s.src}:{int(s.started * 1000)}"))

    # feeding ------------------------------------------------------------------------------------------------
    def feed(self, z: np.ndarray) -> None:
        self._last_feed = time.time()
        if self.rx is not None:
            try:
                self.rx.feed(z)
                self.voice.poll()
                return
            except Exception as e:  # noqa: BLE001 - contract v1.1: fall back to the Decoder, never the other way
                try:
                    self.voice.flush()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    self.rx.close()
                except Exception:  # noqa: BLE001
                    pass
                self._fallback(f"feed: {e!r}")
                self._make_baseline()
        self.dec.feed(z)
        s = self._stream
        if s is not None and time.time() - s.last > STREAM_GAP_S:
            self._close_stream()

    def discontinuity(self, why: str = "gap") -> None:
        """The source lost samples or restarted: never stitch a frame across the hole. A voice call goes on (the
        missing frame numbers are counted by the assembler), unless it times out."""
        if self.rx is not None:
            self.rx.discontinuity(why)
        else:
            self.dec.discontinuity(why)

    def blank(self, n: int) -> None:
        """Half duplex: while our own transmitter is on, the receiver gets silence instead of our own signal. The
        channel is then unknown until the receiver has measured it again."""
        self.blanked_samples += n
        if self.rx is not None:
            self.rx.discontinuity("tx")
            self.voice.flush()
            self.activity.reset()
            return
        self.dec.discontinuity("tx") if hasattr(self.dec, "discontinuity") else None

    def flush(self) -> None:
        if self.rx is not None:
            self.rx.flush()
            self.voice.flush()
            return
        self.dec.flush()
        if self._stream is not None:
            self._close_stream()

    # listen before talk (G1, G4) ---------------------------------------------------------------------------------
    def channel_state(self) -> ChannelState:
        if self.activity is not None:
            r = self.activity.report()
            state = str(r.get("state") or "")
            if state == self._parts["UNKNOWN"]:
                return ChannelState(None, "activity_detector", age_s=r.get("measurement_age_s"), state=state,
                                    detail="the receiver has not measured the channel yet (start, retune or "
                                           "after our own transmission) or the measurement is stale")
            return ChannelState(bool(r.get("busy")), "activity_detector", age_s=r.get("measurement_age_s"),
                                state=state)
        if self._last_feed is None:
            return ChannelState(None, "decoder_carrier", detail="no IQ received yet")
        try:
            on = self.dec._rf_on
        except AttributeError:
            return ChannelState(None, "decoder_carrier", detail="this decoder has no carrier flag")
        return ChannelState(on, "decoder_carrier",
                            age_s=max(0.0, time.time() - self._last_feed),
                            state="CARRIER" if on is True else "IDLE" if on is False else "",
                            detail="carrier flag of the M17 decoder (it does not see non-M17 users)")

    def counters(self) -> dict:
        try:
            c = dict(self.dec.counters())
        except Exception:  # noqa: BLE001
            c = {}
        c["receiver"] = self.receiver
        c["receiver_selection"] = self.receiver_status()
        c["voice_streams"] = self.voice_streams
        c["blanked_samples"] = self.blanked_samples
        if self._offsets:
            c["carrier_offset_hz"] = round(float(np.median(self._offsets)), 0)
            c["carrier_offset_frames"] = len(self._offsets)
        if self.rx is not None:
            m = self.rx.m
            c["afc"] = {"cfo_estimate_hz": m.get("cfo_estimate_hz"), "cfo_total_hz": m.get("cfo_total_hz"),
                        "cfo_residual_hz": m.get("cfo_residual_hz"), "cnr_est_db": m.get("cnr_est_db"),
                        "noise_floor_dbfs": m.get("noise_floor_dbfs"), "clip_fraction": m.get("clip_fraction"),
                        # SDR passband estimator (when present; None otherwise). floor_resets that the gateway did not
                        # cause (see gain_notifications) are worth watching: a broadband interferer looks like a gain step
                        "floor_reliable": m.get("floor_reliable"), "floor_reference_bins": m.get("floor_reference_bins"),
                        "floor_correction_db": m.get("floor_correction_db"), "floor_resets": m.get("floor_resets"),
                        "floor_estimator": m.get("floor_estimator"), "gain_notifications": self.gain_notifications,
                        "floor_resets_unexplained": (None if m.get("floor_resets") is None else
                                                     max(0, int(m["floor_resets"]) - self.gain_notifications))}
            c["activity"] = self.activity.report()
            c["voice"] = dict(self.voice.counters) | {"last": list(self.voice_stats)[-3:]}
        return c

    def close(self) -> None:
        try:
            (self.rx or self.dec).close()
        except Exception:  # noqa: BLE001
            pass


def _r1(v) -> float | None:
    return None if v is None else round(float(v), 1)
