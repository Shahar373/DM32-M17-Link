# SPDX-License-Identifier: MIT
"""Rsp1bRxBackend: a receive-only gateway radio, one SDRplay RSP1B through SoapySDR (or a recording / synthetic IQ).

No transmitter exists here: nothing imports the Pluto or the DM32, ``transmit`` always refuses, and the TX capabilities
are all False. The IQ source is ``m17link_sdr.sources`` and the decoder is the gateway's :class:`M17Demodulator`, the
same code the standalone receiver and the split-SDR backend use.

Levels: the SDR is uncalibrated, so only dBFS / SNR are reported and ``rssi_dbm`` is never filled in.
"""
from __future__ import annotations

import asyncio
import collections
import threading
import time

import numpy as np

from ...config import Config
from ..base import Capabilities, ChannelState, Identity, RadioBackend, RadioError, RxFrame, TxFrame, TxResult
from ..split_sdr import make_rx_source

REFUSAL = "receive-only backend: there is no transmitter"


class Rsp1bRxBackend(RadioBackend):
    kind = "rsp1b"
    physical = True

    def __init__(self, cfg: Config, rx_source_factory=None):
        super().__init__()
        self.cfg = cfg
        self.rc = cfg.radio.rsp1b
        self.rx_factory = rx_source_factory or (lambda: make_rx_source(cfg, self.rc))
        self.src = None
        self.demod = None
        self.hd = None                              # HD LIVE / HD DATA beside M17 (radio/hdair.py)
        self.hd_problem = ""
        self.on_object = lambda key, data, dst: None      # set by core.hddata
        self.errors: collections.deque = collections.deque(maxlen=10)
        self.level: dict = {}
        self.finished = False                       # a recording reached its end
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._last_iq: float | None = None
        for k in ("voice_not_recorded", "voice_filtered"):
            self.counters[k] = 0
        self.config_values = {"frequency_hz": cfg.radio.frequency_hz, "rx_source": self.rc.rx_source}

    def identity(self) -> Identity:
        src = self.src
        return Identity("rsp1b", True, model=f"RX only ({self.rc.rx_source})", driver="m17link_sdr",
                        serial=str(getattr(src, "serial", "") or ""),
                        detail={"device": getattr(src, "device", ""), "rx_kind": getattr(src, "kind", None)})

    def capabilities(self) -> Capabilities:
        return Capabilities(rx_only=True, rx_packet=True, rx_voice=self.rc.voice_record, rx_location=True,
                            channel_occupancy=True, signal_quality=True, reliable_owner="none",
                            reliable_reason=REFUSAL)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop.clear()
        self.finished = False
        from ..modem import M17Demodulator, receiver_fallback
        self.demod = M17Demodulator(self.rc.rx_sample_rate, self.rc.rx_lo_offset_hz, self._emit,
                                    frequency_hz=self.cfg.radio.frequency_hz, receiver=self.cfg.radio.receiver,
                                    on_fallback=receiver_fallback, floor_estimator=self.cfg.radio.floor_estimator,
                                    max_call_s=self.rc.max_call_s)
        self.demod.on_live = self._live
        if self.rc.hd_live or self.rc.hd_data:
            try:
                from ..hdair import HdAir
                self.hd = HdAir(self.rc.rx_sample_rate, self.rc.rx_lo_offset_hz, voice=self.rc.hd_live, data=self.rc.hd_data, on_frame=self._emit,
                                on_object=lambda *a: self.on_object(*a), on_live=self._live, max_call_s=self.rc.max_call_s)
            except Exception as e:  # noqa: BLE001 - without HD, M17 reception goes on
                self.hd, self.hd_problem = None, f"{type(e).__name__}: {e}"[:200]
        self._thread = threading.Thread(target=self._run, name="rsp1b-rx", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()
        if self._thread:
            await asyncio.to_thread(self._thread.join, 5)
        self._thread = None
        if self.demod:
            self.demod.close()
        hd, self.hd = self.hd, None
        if hd:
            await asyncio.to_thread(hd.close)
        self.set_state("stopped")

    async def reconnect(self) -> None:
        await self.stop()
        await self.start()

    # ---- receive ------------------------------------------------------------------------------------------------
    def _allowed(self, f: RxFrame) -> bool:
        r = self.rc
        return ((not r.allowed_sources or f.src.upper() in r.allowed_sources)
                and (not r.allowed_destinations or f.dst.upper() in r.allowed_destinations)
                and (not r.allowed_can or f.can in r.allowed_can))

    def _live(self, kind: str, **k) -> None:
        """Calls that are not kept are not played either."""
        if kind == "start":
            self._live_on = self.rc.voice_record and self._allowed(RxFrame("voice", k["src"], k["dst"], can=k.get("can")))
        if getattr(self, "_live_on", False):
            self.live_rx(kind, **k)

    def _emit(self, f: RxFrame) -> None:
        if f.kind == "voice":
            if not self.rc.voice_record:
                self.counters["voice_not_recorded"] += 1
                return
            if not self._allowed(f):
                self.counters["voice_filtered"] += 1
                return
        s = f.signal
        if s.level_dbfs is not None or s.snr_db is not None:
            self.level = {"level_dbfs": s.level_dbfs, "snr_db": s.snr_db, "above_floor_db": s.above_floor_db,
                          "at": f.rx_time, "src": f.src}
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _state(self, s: str, d: str = "") -> None:
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self.set_state, s, d)

    def _error(self, e: Exception) -> str:
        code = str(getattr(e, "status", "") or type(e).__name__)
        self.errors.append({"at": time.time(), "code": code, "text": str(e)[:300]})
        return f"{code}: {e}"

    def _run(self) -> None:
        backoff = self.cfg.radio.reconnect_backoff_s
        while not self._stop.is_set():
            try:
                self._state("connecting")
                self.src = self.rx_factory()
                self.src.open()
                self._state("connected", "receive only")
                backoff = self.cfg.radio.reconnect_backoff_s
                self._read_loop()
            except EOFError:
                self.demod.flush()
                if self.hd:
                    self.hd.flush()
                self.finished = True
                self._state("connected", "recording finished")
                self._close_source()
                return
            except Exception as e:  # noqa: BLE001
                self.counters["reconnects"] += 1
                self._state("reconnecting", self._error(e))
                if self.demod:
                    self.demod.discontinuity("receiver lost")
                if self.hd:
                    self.hd.discontinuity()
            self._close_source()
            if self._stop.wait(backoff):
                return
            backoff = min(self.cfg.radio.reconnect_backoff_max_s, backoff * 2)

    def _read_loop(self) -> None:
        live = self.src.label != "LIVE"
        self.demod.simulated = live                  # SYNTHETIC / REPLAY frames are labelled and never leave as real
        while not self._stop.is_set():
            b = self.src.read(timeout=1.0)
            if b is None:
                continue
            if b.gap or getattr(b, "retuned", False):
                self.demod.discontinuity("gap" if b.gap else "retuned")
                if self.hd:
                    self.hd.discontinuity()
            self._last_iq = time.time()
            z = np.asarray(b.z, dtype=np.complex64)
            self.demod.feed(z)
            if self.hd:
                self.hd.simulated = live
                self.hd.feed(z)

    def _close_source(self) -> None:
        try:
            if self.src is not None:
                self.src.close()
        except Exception:  # noqa: BLE001
            pass

    # ---- what the gateway and the UI ask ------------------------------------------------------------------------
    def channel_state(self) -> ChannelState:
        d = self.demod
        if d is None or self.state not in ("connected", "rx"):
            return ChannelState(None, "none", detail=f"the receiver is not running ({self.state})")
        return d.channel_state()

    def device_tx_ready(self) -> tuple[bool, str]:
        return False, REFUSAL

    async def transmit(self, frame: TxFrame) -> TxResult:
        now = time.time()
        return TxResult(False, now, now, 0.0, REFUSAL)

    async def configure(self, **values) -> dict:
        raise RadioError("the receive-only backend is configured in the configuration file")

    def data_path(self) -> dict:
        age = None if self._last_iq is None else max(0.0, time.time() - self._last_iq)
        ok = self.state in ("connected", "rx") and age is not None and age <= 5.0
        return {"basis": "iq", "ok": ok, "age_s": None if age is None else round(age, 2), "max_age_s": 5.0}

    def health(self) -> dict:
        h = super().health()
        h["rx_only"] = True
        h["errors"] = list(self.errors)
        h["replay_finished"] = self.finished
        h["last_iq_age_s"] = None if self._last_iq is None else round(time.time() - self._last_iq, 2)
        info = self.src.info() if self.src is not None else {}
        h["source"] = info
        h["sample_rate"] = info.get("rate") or self.rc.rx_sample_rate
        h["gaps"], h["overflows"] = info.get("gaps", 0), info.get("overflows", 0)
        h["overload_reports"] = info.get("overload_reports", 0)
        h["level"] = dict(self.level) | {"rssi_dbm": None,
                                         "basis": "uncalibrated SDR: dBFS of the converter only, no dBm"}
        h["voice"] = {"recording": self.rc.voice_record, "telegram": self.rc.voice_telegram}
        h["hd"] = self.hd.health() if self.hd else {"live": False, "data": False, "problem": self.hd_problem}
        if self.demod:
            h["modem"] = self.demod.counters()
            h["call"], h["last_call"] = self.demod.call, self.demod.last_call
        return h
