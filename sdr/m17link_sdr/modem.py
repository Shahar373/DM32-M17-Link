# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""The SDR modem as one object: IQ in, gateway-compatible events out (schema ``m17link.sdr.event.v1``).

  ModemSession(rate, offset) = ModemReceiver (AFC + the existing decoder) + VoiceAssembler + ActivityDetector
                               + telemetry, emitting dict events through one callback.

Event types (every event: ``schema``, ``type``, ``label``, ``time`` (wall, s), ``signal_time_s``):
  packet     a validated text message (SMS / VD packet / VD in a 1600 stream): src, dst, can, kind, text,
             payload_hex, vd_id, vd_dst, vd_crc, vd_repeat, signal {level_dbfs, snr_db, above_floor_db, rssi_dbm: null}, rf {cfo_hz, ...}
  ack        a standalone VD ACK (type 6), as heard: src, dst, vd_dst, wire_id, acked_id, result, vd_crc, duplicate
             (reported only; the SDR layer never matches, times out or retries; contract v1.4)
  location   a validated position report (VD location, META GNSS): src, protocol, location
  voice      a finished voice stream: src, dst, mode, codec_hex (Codec 2 payload bytes; time-ordered, gaps concealed), frame stats
             (all frame counts, ``fill`` and duration_s are in M17 STREAM frames of 40 ms; ``units`` spells both units out)
  activity   a channel state change: state, busy, confidence, measurement_age_s
  telemetry  a periodic snapshot (telemetry.py), when ``telemetry_every_s`` is set

``to_rx_frame_kwargs`` maps an event onto the gateway's RxFrame fields (gateway/vgw/m17link_vgw/radio/base.py) without
importing the gateway. The SDR layer knows nothing of Telegram, users, routing or storage.
"""
from __future__ import annotations

import time
from typing import Callable

import numpy as np

from . import telemetry
from .activity import ActivityDetector
from .modem_rx import ModemReceiver
from . import voice
from .voice import VoiceAssembler, VoiceStream

SCHEMA = "m17link.sdr.event.v1"


class ModemSession:
    def __init__(self, rate: float, offset_hz: float, on_event: Callable[[dict], None], *, label: str = "LIVE",
                 frequency_hz: float | None = None, telemetry_every_s: float | None = None,
                 conceal: str = "repeat_then_mute", source: dict | None = None, hw_stats=None, **rx_kw):
        self.on_event, self.label, self.conceal = on_event, label, conceal
        self.source = source or {}
        self.hw_stats = hw_stats            # callable -> dict (device stats), or None
        # one time base for the assembler's events and its timeout: the session's signal time (samples released to
        # the decoder / rate). The decoder's own sample count restarts at every discontinuity.
        self.voice = VoiceAssembler(on_stream=self._voice, clock=lambda: self.rx.n_out / self.rx.rate)
        self.rx = ModemReceiver(rate, offset_hz, label=label, frequency_hz=frequency_hz, on_message=self._message,
                                on_location=self._location, on_ack=self._ack_report, on_event=self.voice.event,
                                **rx_kw)
        self.activity = ActivityDetector(rate).attach(self.rx)
        self._last_state = self.activity.state
        self.telemetry_every = telemetry_every_s
        self._next_tel = telemetry_every_s or 0.0
        self.counts = {"packet": 0, "location": 0, "voice": 0, "activity": 0, "telemetry": 0, "ack": 0}

    # ---- emit ----------------------------------------------------------------------------------------------------
    def _base(self, typ: str) -> dict:
        return {"schema": SCHEMA, "type": typ, "label": self.label, "time": time.time(),
                "signal_time_s": round(self.rx.n_out / self.rx.rate, 4)}

    def _emit(self, ev: dict) -> None:
        self.counts[ev["type"]] += 1
        self.on_event(ev)

    def _message(self, m) -> None:
        if m.kind == "vd_stream" and self.voice.cur is not None:
            pass          # VD text riding on a 1600 voice stream is still a text message: reported here too
        self._emit(self._base("packet") | {
            "kind": m.kind, "src": m.src, "dst": m.dst, "can": m.can, "text": m.text, "payload_hex": m.payload_hex,
            "vd_id": m.vd_id, "vd_ack_requested": m.vd_ack_requested, "message_id": m.id,
            "vd_dst": m.vd_dst, "vd_crc": m.vd_crc, "vd_repeat": m.vd_repeat,
            "signal": telemetry.signal_report(self.rx),
            "rf": {"cfo_hz": self.rx.m["cfo_total_hz"], "frequency_hz": m.frequency_hz,
                   "sync_error": self.rx.m["sync_error"]}})

    def _ack_report(self, a) -> None:
        """A standalone VD ACK (contract v1.4). Reported as heard; matching, timeouts and retries are not done here."""
        self._emit(self._base("ack") | {
            "kind": a.kind, "src": a.src, "dst": a.dst, "vd_dst": a.vd_dst, "wire_id": a.wire_id,
            "acked_id": a.acked_id, "result": a.result, "vd_crc": a.crc, "duplicate": a.duplicate, "ack_id": a.id,
            "signal": telemetry.signal_report(self.rx),
            "rf": {"cfo_hz": self.rx.m["cfo_total_hz"], "frequency_hz": a.frequency_hz,
                   "sync_error": self.rx.m["sync_error"]}})

    def _location(self, r) -> None:
        self._emit(self._base("location") | {"kind": r.kind, "src": r.src, "protocol": r.protocol,
                                              "location": r.location, "vd_id": r.vd_id,
                                              "signal": telemetry.signal_report(self.rx)})

    def _voice(self, s: VoiceStream) -> None:
        codec, fill = s.codec_bytes(self.conceal)
        self._emit(self._base("voice") | {"src": s.src, "dst": s.dst, "mode": s.mode, "can": s.can,
                                          "codec_hex": codec.hex(), "fill": fill, "stats": s.stats(), "units": voice.units(s.mode),
                                          "signal": telemetry.signal_report(self.rx)})

    # ---- input ---------------------------------------------------------------------------------------------------
    def feed(self, z: np.ndarray, block_wall: float | None = None) -> None:
        self.rx.feed(z, block_wall)
        self._after()

    def _after(self) -> None:
        self.voice.poll()
        st = self.activity.state
        if st != self._last_state:
            self._last_state = st
            self._emit(self._base("activity") | self.activity.report())
        if self.telemetry_every is not None and self.rx.n_in / self.rx.rate >= self._next_tel:
            self._next_tel += self.telemetry_every
            self._emit(self._base("telemetry") | {"telemetry": self.telemetry()})

    def telemetry(self) -> dict:
        hw = self.hw_stats() if callable(self.hw_stats) else (self.hw_stats or None)
        return telemetry.snapshot(self.rx, label=self.label, source=self.source, hw=hw, activity=self.activity)

    def discontinuity(self, why: str = "gap") -> None:
        self.rx.discontinuity(why)
        self.voice.flush()
        self.activity.reset()

    def flush(self) -> None:
        self.rx.flush()
        self.voice.flush()
        self._after()

    def close(self) -> None:
        self.flush()
        self.rx.decoder.close()

    def channel_busy(self) -> bool:
        return self.activity.busy()


def to_rx_frame_kwargs(ev: dict) -> dict | None:
    """Keyword arguments for the gateway's RxFrame(...) (no gateway import here)."""
    sig = {k: v for k, v in (ev.get("signal") or {}).items() if k in ("rssi_dbm", "level_dbfs", "snr_db",
                                                                      "above_floor_db", "fec_corrected")}
    simulated = ev.get("label") != "LIVE"
    if ev["type"] == "packet":
        out = {"kind": "text", "src": ev["src"], "dst": ev["dst"], "text": ev["text"],
               "payload": bytes.fromhex(ev["payload_hex"]), "vd_id": ev.get("vd_id"), "signal": sig,
               "rx_time": ev["time"], "can": ev.get("can"), "simulated": simulated, "raw_id": ev["message_id"]}
        if ev.get("vd_id") is not None:
            # R-SDR-1: the wire facts the Gateway's duplicate key and receipt need, unchanged. ``vd_dst`` (the VD DST
            # field) is not an RxFrame field; it is in the event, and when set it replaces ``dst`` for addressing.
            out |= {"ackreq": bool(ev.get("vd_ack_requested")), "text_crc": ev.get("vd_crc"),
                    "vd_repeat": bool(ev.get("vd_repeat", False))}
            if ev.get("vd_dst"):
                out["dst"] = ev["vd_dst"]
        return out
    if ev["type"] == "ack":
        return {"kind": "ack", "src": ev["src"], "dst": ev.get("vd_dst") or ev["dst"], "vd_id": ev["wire_id"],
                "ack_for": ev["acked_id"], "ack_result": ev["result"], "text_crc": ev.get("vd_crc"), "signal": sig,
                "rx_time": ev["time"], "simulated": simulated, "raw_id": ev["ack_id"]}
    if ev["type"] == "voice":
        return {"kind": "voice", "src": ev["src"], "dst": ev["dst"], "voice_frames": bytes.fromhex(ev["codec_hex"]),
                "voice_mode": ev["mode"], "signal": sig, "rx_time": ev["time"], "can": ev.get("can"),
                "simulated": simulated, "raw_id": f"voice:{ev['src']}:{int(ev['time'] * 1000)}"}
    if ev["type"] == "location":
        return {"kind": "location", "src": ev["src"], "location": dict(ev["location"]) | {"protocol": ev["protocol"]},
                "vd_id": ev.get("vd_id"), "signal": sig, "rx_time": ev["time"], "simulated": simulated}
    return None


def voice_loss_evidence(ev: dict) -> dict | None:
    """G-3: what the receiver knows about lost frames of one finished voice stream, for the Gateway's voice record
    (``evidence.engine.stats``). A separate function, not an ``RxFrame`` field: ``RxFrame`` has no loss attribute and
    unknown keyword arguments would break it.

    ``lost`` is a LOWER BOUND of frames never heard: interior gaps (exact: slots of the frame-number span that did not
    arrive) plus the ``lead`` frames before the first heard one (a call starts at frame number 0). Frames lost at the
    TAIL cannot be counted when the end-of-stream frame was missed: then ``tail_unknown`` is true and ``lost_exact`` is
    false. ``untrusted`` frames arrived with a doubtful frame number or FEC and are not in the audio. None: not a voice event."""
    if ev.get("type") != "voice":
        return None
    st = ev["stats"]
    return {"lost": int(st["frames_lost_min"]), "lost_interior": int(st["frames_missing"]),
            "lost_lead": int(st["frames_lead_missing"]), "lead_unknown": bool(st.get("lead_unknown", False)), "tail_unknown": bool(st["tail_unknown"]),
            "lost_exact": not st["tail_unknown"], "frames_ok": int(st["frames_ok"]),
            "frames_untrusted": int(st["frames_untrusted"]), "frames_span": int(st["frames_span"]),
            "frames_implausible": int(st.get("frames_implausible", 0)), "end_reason": st["end_reason"],
            "fec_corrected_mean": st["fec_corrected_mean"], "source": "sdr_voice_assembler"}
