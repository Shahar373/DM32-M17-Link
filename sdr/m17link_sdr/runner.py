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


class LocationJsonl:
    """Appends m17link.location.v1 events, one per line, for the Station Map's ``replay`` (Phase 16). The file is
    the operator's choice ([location] jsonl); nothing is sent anywhere."""

    def __init__(self, path: str, source: str):
        import pathlib
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.source = source
        self._lock = threading.Lock()

    def write(self, ev: dict) -> None:
        import json
        with self._lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False, separators=(",", ":")) + "\n")


def make_source(cfg, *, label: str | None = None, items: list | None = None, realtime: bool = True,
                repeat: bool | None = None):
    """The IQ source the configuration names. ``repeat`` (synthetic only): None follows
    ``[receiver] synthetic_repeat``; True or False overrides it (IR-7)."""
    r = cfg.receiver
    if repeat is None:
        repeat = bool(getattr(r, "synthetic_repeat", False))
    centre = r.channel_hz - r.lo_offset_hz if r.channel_hz else None
    if r.source == "sdrconnect":
        s = sources.SdrConnectSource(r.host, r.port, rate=r.sample_rate, centre_hz=centre if r.control else None,
                                     control=r.control, lna_state=None if r.lna_state < 0 else r.lna_state,
                                     antenna=r.antenna or None, device_serial=r.device_serial or None,
                                     device_name=r.device_name or None)
    elif r.source == "pluto_iio":
        s = sources.PlutoIioSource(r.pluto_uri, rate=r.sample_rate, channel_hz=r.channel_hz,
                                   lo_offset_hz=r.lo_offset_hz, gain_db=None if r.gain_db < 0 else r.gain_db,
                                   gain_mode=r.pluto_gain_mode, bandwidth_hz=r.bandwidth_hz or None,
                                   buffer_samples=r.pluto_buffer_samples)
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
        # IR-7: repeat reaches the synthetic source from the call or from the configuration (Phase 16.2: the
        # Phase 16 change added the argument, but no caller passed it, so the worker's soak was still many sessions)
        s = sources.SyntheticSource(its, rate=r.sample_rate, offset_hz=r.lo_offset_hz,
                                    centre_hz=centre or 433_425_000.0, realtime=realtime, repeat=repeat)
    else:
        raise ValueError(r.source)
    if label:
        s.label = label
    return s


class ReceiverRun:
    def __init__(self, cfg, source, api=None, *, log_root=None, on_message=None, quiet_decoder=False,
                 on_block=None, on_location=None, status_file=None, receiver: str = "baseline"):
        self.cfg, self.src, self.api = cfg, source, api
        # "baseline": the Decoder (unchanged default); "modem": ModemReceiver (AFC, 6 kHz channel filter), opt-in
        if receiver not in ("baseline", "modem"):
            raise ValueError(f"receiver must be baseline or modem, not {receiver!r}")
        self.receiver_kind = receiver
        self.receiver_active: str | None = None    # what actually decodes: "modem", or "baseline" (also after a fallback)
        self.receiver_fallbacks: list[dict] = []
        self.on_message = on_message
        self.on_location = on_location    # Phase 16: LocationReport callback (never Telegram)
        self.status_file = status_file    # IR-5 (Phase 16): a machine-readable status, written atomically
        self._status_written = 0.0
        self.locations: list = []
        loc = getattr(cfg, "location", None)
        self.hd = None                    # hd.HdMonitor when [hd] enabled: beside the decoder, never in its way
        self.loc_jsonl = LocationJsonl(loc.jsonl, loc.station_id) if loc is not None and loc.jsonl else None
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
        self.log = SessionLog(self.log_root, self.src.label, self.cfg.public(), self.src.info(),
                              store_positions=self.cfg.location.store_history)
        loc = getattr(self.cfg, "location", None)
        self._rx_kw = dict(label=self.src.label, invert=r.invert, frequency_hz=channel, on_message=self._message,
                           on_event=self._dec_event, on_location=self._location,
                           decode_location=loc.decode if loc is not None else True,
                           location_format_b=loc.format_b if loc is not None else False)
        self.decoder = None
        if self.receiver_kind == "modem":
            try:
                from .modem_rx import ModemReceiver
                # measure_level: the session log keeps its RF_DETECTED levels
                self.decoder = ModemReceiver(self.src.rate, offset, measure_level=True, **self._rx_kw)
                self.receiver_active = "modem"
            except Exception as e:  # noqa: BLE001  any failure of the opt-in receiver: the original one takes over
                self._fallback(f"{type(e).__name__}: {e}", offset)
        if self.decoder is None:
            self.decoder = Decoder(self.src.rate, offset, **self._rx_kw)
            self.receiver_active = self.receiver_active or "baseline"
        if getattr(getattr(self.cfg, "hd", None), "enabled", False):
            self._hd(self._hd_open, offset)
        self.bridge = Bridge(self.cfg, self.api, log=self.log, source_kind=self.src.kind, device=self.src.device)
        self.state = sources.RECEIVING_IQ
        self.log.event("DEVICE", device=self.src.device, serial=self.src.serial, source=self.src.kind,
                       rate=self.src.rate, centre_hz=self.src.centre_hz, caps=self.src.caps)

    def _fallback(self, why: str, offset: float) -> None:
        """Record a fall back from the modem receiver to the original Decoder (opt-in receiver only)."""
        self.receiver_active = "baseline"
        self.receiver_fallbacks.append({"t": time.time(), "reason": why[:300]})
        if getattr(self, "log", None) is not None:
            self.log.event("RECEIVER_FALLBACK", requested=self.receiver_kind, active="baseline", reason=why[:300],
                           offset_hz=offset)

    def _hd_open(self, offset: float) -> None:
        from .hd import HdMonitor

        def log(e):
            self.log.event(e["event"], **{k: v for k, v in e.items() if k != "event"})
        self.hd = HdMonitor(self.src.rate, offset, label=self.src.label, on_event=log, invert=self.cfg.receiver.invert, save_dir=self.cfg.hd.save_dir)

    def _hd(self, call, *a) -> None:
        """One call of the experimental HD receiver. If it fails, it stops; M17 reception goes on."""
        try:
            call(*a)
        except Exception as e:  # noqa: BLE001
            self.hd = None
            self.log.event("HD_ERROR", mode="HD", experimental=True, error=f"{type(e).__name__}: {e}"[:300], receiving=False)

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

    def _location(self, r) -> None:
        """A decoded location (Phase 16): into the session log and, if configured, the Station Map's JSONL. Never
        offered to the Telegram bridge."""
        self.locations.append(r)
        del self.locations[:-200]
        loc = r.location
        lc = getattr(self.cfg, "location", None)
        ev = r.to_event(lc.station_id if lc is not None else "sdr", receiver_id=self.src.device or self.src.kind)
        # the session log carries the m17link.location.v1 event itself: the Home Station reads it (IR-8)
        self.log.event("LOCATION", loc_id=r.id, kind=r.kind, src=r.src, protocol=r.protocol, vd_id=r.vd_id,
                       label=r.label, frequency_hz=r.frequency_hz, level_dbfs=r.level_dbfs,
                       latitude=loc.get("latitude", loc.get("lat_deg")),
                       longitude=loc.get("longitude", loc.get("lon_deg")),
                       fix_time=loc.get("fix_time"), position_source=loc.get("position_source"),
                       validity=loc.get("validity"), location_v1=ev)
        if self.loc_jsonl is not None:
            self.loc_jsonl.write(r.to_event(self.loc_jsonl.source, receiver_id=self.src.device or self.src.kind))
        if self.on_location:
            self.on_location(r)

    def write_status(self, force: bool = False) -> None:
        """IR-5: the receiver's own status snapshot as JSON (atomic replace), at most once a second."""
        if not self.status_file:
            return
        now = time.time()
        if not force and now - self._status_written < 1.0:
            return
        self._status_written = now
        import json
        import os
        import pathlib
        p = pathlib.Path(self.status_file)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        st = self.status()
        st["written"] = now
        st["pid"] = os.getpid()
        tmp.write_text(json.dumps(st, default=str, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)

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
        if self.hd:
            self._hd(self.hd.retune, self.src.rate, off)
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
                if self.hd:
                    self._hd(self.hd.discontinuity)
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
            if self.hd:
                self._hd(self.hd.retune, self.src.rate, off)
        elif b.gap:
            self.decoder.discontinuity("gap")
            if self.hd:
                self._hd(self.hd.discontinuity)
            self.log.event("DISCONTINUITY", reason="samples lost before this block")
        rf = self.decoder.stages.c["rf_detected"]
        try:
            self.decoder.feed(b.z, b.wall)
        except Exception as e:  # noqa: BLE001
            if self.receiver_active != "modem":
                raise
            # the opt-in receiver failed while running: the original decoder takes over and is fed this same block
            # (a frame that started in earlier blocks is lost, as at any discontinuity)
            self._fallback(f"{type(e).__name__}: {e}", self.channel_hz - (self.src.centre_hz or 0))
            self.decoder = Decoder(self.src.rate, self.channel_hz - (self.src.centre_hz or 0), **self._rx_kw)
            rf = self.decoder.stages.c["rf_detected"]
            self.decoder.feed(b.z, b.wall)
        if self.hd:
            self._hd(self.hd.feed, b.z)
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
            self.write_status()
            if on_tick and time.time() >= next_tick:
                on_tick(self.status())
                next_tick = time.time() + tick_s
        return self.close()

    def close(self) -> dict:
        if self.decoder:
            self.decoder.flush()
        if self.hd:
            self._hd(self.hd.close)
        left = []
        if self.bridge:
            self.bridge.drain(5.0 if self.bridge.enabled else 0)
            left = self.bridge.stop()
        st = self.status()
        if self.status_file:
            try:
                self.write_status(force=True)
            except OSError:
                pass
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
            "locations": len(self.locations),
            "uptime_s": round(time.time() - self.t_start, 1), "notes": si["notes"][-3:],
            "receiver": {"requested": self.receiver_kind, "active": self.receiver_active,
                         "fallbacks": len(self.receiver_fallbacks),
                         "last_fallback": self.receiver_fallbacks[-1]["reason"] if self.receiver_fallbacks else None},
            **({"hd": self.hd.status()} if self.hd else {}),
        }
