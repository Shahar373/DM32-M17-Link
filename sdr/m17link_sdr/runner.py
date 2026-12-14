# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""The receive loop: IQ source -> decoder -> session log -> Telegram bridge, with a status snapshot that shows where
the signal path stops (brief A5). Receive only."""
from __future__ import annotations

import threading
import time

from . import sources
from .bridge import Bridge
from .decoder import Decoder
from .session import SessionLog


def make_source(cfg, *, label: str | None = None, items: list | None = None, realtime: bool = True):
    r = cfg.receiver
    centre = r.channel_hz - r.lo_offset_hz if r.channel_hz else None
    if r.source == "sdrconnect":
        s = sources.SdrConnectSource(r.host, r.port, rate=r.sample_rate, centre_hz=centre if r.control else None,
                                     control=r.control, lna_state=None if r.lna_state < 0 else r.lna_state,
                                     antenna=r.antenna or None, device_serial=r.device_serial or None,
                                     device_name=r.device_name or None)
    elif r.source in ("soapy", "pluto"):
        args = r.soapy_args if r.source == "soapy" else (r.soapy_args if "pluto" in r.soapy_args
                                                         else "driver=plutosdr")
        s = sources.SoapySource(args, rate=r.sample_rate, centre_hz=centre,
                                gain_db=None if r.gain_db < 0 else r.gain_db, antenna=r.antenna or None,
                                ppm=r.ppm or None, bandwidth_hz=r.bandwidth_hz or None)
    elif r.source == "file":
        s = sources.FileSource(r.file, centre_hz=None, realtime=realtime)
    elif r.source == "synthetic":
        from .synth import FIELD_MESSAGES
        its = items or [{"kind": "sms", "text": t, "src": (cfg.filters.allowed_sources or ["N0CALL"])[0]}
                        for t in FIELD_MESSAGES]
        s = sources.SyntheticSource(its, rate=r.sample_rate, offset_hz=r.lo_offset_hz,
                                    centre_hz=centre or 433_425_000.0, realtime=realtime)
    else:
        raise ValueError(r.source)
    if label:
        s.label = label
    return s


class ReceiverRun:
    def __init__(self, cfg, source, api=None, *, log_root=None, on_message=None, quiet_decoder=False,
                 on_block=None):
        self.cfg, self.src, self.api = cfg, source, api
        self.on_message = on_message
        self.on_block = on_block          # called with each IQ block after decoding (spectrum displays)
        self.log_root = log_root or cfg.log_dir()
        self.state = "STARTING"
        self.error = ""
        self.t_start = time.time()
        self.t_last_iq: float | None = None
        self.t_last_sync: float | None = None
        self.t_last_msg: float | None = None
        self.messages: list = []
        self.decoder: Decoder | None = None
        self.bridge: Bridge | None = None
        self.log: SessionLog | None = None
        self.stop_event = threading.Event()
        rs = getattr(cfg.receiver, "reconnect_s", 0) or 0
        self.reconnect_s = rs if source.kind in ("sdrconnect", "soapy") else 0   # live receivers only
        self._lost_at: float | None = None
        self._next_try = 0.0
        self._stall_logged = False

    # ---- lifecycle --------------------------------------------------------------------------------------------
    def open(self) -> None:
        try:
            self.src.open()
        except sources.SourceError as e:
            self.state = e.status if e.status in (sources.NO_DEVICE, sources.DEVICE_BUSY) else "CONFIG_ERROR"
            self.error = str(e)
            raise
        r = self.cfg.receiver
        channel = r.channel_hz or ((self.src.centre_hz or 0) + r.lo_offset_hz)
        offset = channel - (self.src.centre_hz or channel - r.lo_offset_hz)
        self.channel_hz = channel
        self.log = SessionLog(self.log_root, self.src.label, self.cfg.public(), self.src.info())
        self.decoder = Decoder(self.src.rate, offset, label=self.src.label, invert=r.invert, frequency_hz=channel,
                               on_message=self._message, on_event=self._dec_event)
        self.bridge = Bridge(self.cfg, self.api, log=self.log, source_kind=self.src.kind, device=self.src.device)
        self.state = sources.RECEIVING_IQ
        self.log.event("DEVICE", device=self.src.device, serial=self.src.serial, source=self.src.kind,
                       rate=self.src.rate, centre_hz=self.src.centre_hz, caps=self.src.caps)

    def _dec_event(self, d: dict) -> None:
        """The receiver's stage events, as the session log's RF_DETECTED .. CRC_VALID trail."""
        ev = d.get("event")
        if ev == "sync":
            self.t_last_sync = time.time()
            self.log.event("M17_SYNC", sample=d.get("sample"))
        elif ev == "lsf":
            if d.get("crc_ok"):
                from .decoder import lsf_fields
                f = lsf_fields(bytes.fromhex(d["lsf"]))
                self.log.event("LSF_VALID", src=f["src"], dst=f["dst"], can=f["can"], type=f["type"])
            else:
                self.log.event("LSF_FAIL")
        elif ev == "packet":
            self.log.event("PACKET_RECEIVED", bytes=len(d.get("data", "")) // 2)
            self.log.event("CRC_VALID" if d.get("crc_ok") else "CRC_FAIL")

    def _message(self, m) -> None:
        self.t_last_msg = time.time()
        self.messages.append(m)
        del self.messages[:-200]
        self.log.message(m)
        self.bridge.offer(m)
        if self.on_message:
            self.on_message(m)

    def _reconnect(self, timeout: float) -> bool:
        """The receiver or SDRconnect went away: try again every reconnect_s; nothing is decoded meanwhile."""
        now = time.time()
        if now < self._next_try:
            self.stop_event.wait(min(timeout, self._next_try - now))
            return True
        try:
            self.src.close()
        except Exception:  # noqa: BLE001 - the old connection is gone anyway
            pass
        try:
            self.src.open()
        except sources.SourceError as e:
            self.state = e.status if e.status in (sources.NO_DEVICE, sources.DEVICE_BUSY) else "CONFIG_ERROR"
            self.error = str(e)
            self._next_try = time.time() + self.reconnect_s
            return True
        off = self.channel_hz - (self.src.centre_hz or 0)
        try:
            self.decoder.retune(self.src.rate, off, self.channel_hz)
        except ValueError as e:
            self.state, self.error = "CONFIG_ERROR", f"the reconnected SDR is not on the channel: {e}"
            self.log.event("SOURCE_ERROR", status="CONFIG_ERROR", error=self.error)
            return False
        self.log.event("DEVICE_RECONNECTED", device=self.src.device, serial=self.src.serial,
                       rate=self.src.rate, centre_hz=self.src.centre_hz, after_s=round(time.time() - self._lost_at, 1))
        self.bridge.device = self.src.device
        self._lost_at, self.state, self.error = None, sources.RECEIVING_IQ, ""
        return True

    def step(self, timeout: float = 1.0) -> bool:
        """Read and decode one block. False when the source ended (a file) or failed for good."""
        if self._lost_at is not None:
            return self._reconnect(timeout)
        try:
            b = self.src.read(timeout)
        except EOFError:
            return False
        except sources.SourceError as e:
            self.state, self.error = e.status, str(e)
            self.log.event("SOURCE_ERROR", status=e.status, error=str(e))
            if self.reconnect_s > 0 and e.status in (sources.NO_DEVICE, sources.DEVICE_BUSY):
                self.decoder.discontinuity("receiver lost")
                self.log.event("DEVICE_LOST", device=self.src.device, error=str(e), retry_s=self.reconnect_s)
                self._lost_at, self._next_try = time.time(), time.time() + self.reconnect_s
                return True
            return False
        if b is None:
            if (self.t_last_iq is not None and time.time() - self.t_last_iq > 3 and not self._stall_logged
                    and self.log):
                self._stall_logged = True
                self.log.event("IQ_STALLED", seconds=round(time.time() - self.t_last_iq, 1), device=self.src.device)
            return True
        if self._stall_logged:
            self._stall_logged = False
            self.log.event("IQ_RESUMED", device=self.src.device)
        if b.device_changed is not None:
            self.log.event("DEVICE_CHANGED", device=b.device_changed or "(none)", rate=self.src.rate,
                           centre_hz=self.src.centre_hz)
            self.bridge.device = self.src.device
        if b.retuned:
            if b.gap:       # lost samples too: the retune below rebuilds the decoder, which covers both
                self.log.event("DISCONTINUITY", reason="samples lost before this block (with a retune)")
            off = self.channel_hz - (self.src.centre_hz or 0)
            try:
                self.decoder.retune(self.src.rate, off, self.channel_hz)
                self.log.event("RETUNED", rate=self.src.rate, centre_hz=self.src.centre_hz, offset_hz=off)
            except ValueError as e:
                self.state, self.error = "CONFIG_ERROR", f"the SDR was retuned away from the channel: {e}"
                self.log.event("SOURCE_ERROR", status="CONFIG_ERROR", error=self.error)
                return False
        elif b.gap:
            self.decoder.discontinuity("gap")
            self.log.event("DISCONTINUITY", reason="samples lost before this block")
        rf = self.decoder.stages.c["rf_detected"]
        self.decoder.feed(b.z, b.wall)
        if self.on_block:
            self.on_block(b.z)
        if self.decoder.stages.c["rf_detected"] != rf:
            self.log.event("RF_DETECTED", level_dbfs=self.decoder.level.last_dbfs,
                           above_floor_db=self.decoder.level.last_above)
        self.t_last_iq = time.time()
        return True

    def run(self, seconds: float | None = None, on_tick=None, tick_s: float = 1.0) -> dict:
        end = time.time() + seconds if seconds else None
        next_tick = time.time()
        while not self.stop_event.is_set() and (end is None or time.time() < end):
            if not self.step(0.5):
                break
            if on_tick and time.time() >= next_tick:
                on_tick(self.status())
                next_tick = time.time() + tick_s
        return self.close()

    def close(self) -> dict:
        if self.decoder:
            self.decoder.flush()
        left = []
        if self.bridge:
            self.bridge.drain(5.0 if self.bridge.enabled else 0)
            left = self.bridge.stop()
        st = self.status()
        try:
            self.src.close()
        except Exception:  # noqa: BLE001 - closing must not hide the summary
            pass
        if self.decoder:
            self.decoder.close()
        summary = {"status": st, "not_forwarded": [{"id": m.id, "src": m.src, "text": m.text} for m in left]}
        if self.log:
            summary["log_dir"] = str(self.log.dir)
            self.log.close(summary)
        return summary

    # ---- status -----------------------------------------------------------------------------------------------
    def overall(self) -> str:
        if self.state in (sources.NO_DEVICE, sources.DEVICE_BUSY, "CONFIG_ERROR", "STARTING"):
            return self.state
        now = time.time()
        if self.t_last_iq is None or now - self.t_last_iq > 3:
            return sources.NO_DEVICE if self.t_last_iq is None else "IQ_STALLED"
        if self.t_last_msg and now - self.t_last_msg < 60:
            return sources.PACKET_VALID
        if self.t_last_sync and now - self.t_last_sync < 30:
            return sources.M17_DETECTED
        return sources.NO_M17_SYNC if now - self.t_start > 5 else sources.RECEIVING_IQ

    def status(self) -> dict:
        d = self.decoder
        st = d.stages.c if d else {}
        si = self.src.info()
        last = d.last_message if d else None
        return {
            "status": self.overall(), "error": self.error, "label": self.src.label, "source": si["kind"],
            "device": si["device"], "serial": si["serial"], "caps": si.get("caps", {}), "channel_hz": getattr(self, "channel_hz", None),
            "centre_hz": si["centre_hz"], "rate": si["rate"], "measured_rate": si["measured_rate"],
            "iq_samples": si["samples"], "overflows": si["overflows"], "gaps": si["gaps"],
            "duplicate_buffers": si["duplicate_buffers"], "overload_reports": si["overload_reports"],
            "level_dbfs": d.level.last_dbfs if d else None, "above_floor_db": d.level.last_above if d else None,
            "stages": dict(st), "reject_reasons": dict(d.stages.reject_reasons) if d else {},
            "summary": d.stages.summary() if d else None,
            "last_message": ({"src": last.src, "dst": last.dst, "text": last.text, "t": last.t_wall,
                              "kind": last.kind} if last else None),
            "telegram": self.bridge.status() if self.bridge else {"state": "TELEGRAM_DISABLED"},
            "uptime_s": round(time.time() - self.t_start, 1), "notes": si["notes"][-3:],
        }
