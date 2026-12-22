# SPDX-License-Identifier: MIT
"""SplitSdrBackend: receive with one SDR (SDRplay RSP1B through SDRconnect or SoapySDR, or a recorded file),
transmit with the ADALM-PLUTO. The operator's lab used exactly this pair (RSP1B RX, Pluto TX).
Status: IMPLEMENTED; RX path HOST_VERIFIED with the file / synthetic sources; hardware HARDWARE_UNVERIFIED.

RX reuses the SDR receiver's sources unchanged (``m17link_sdr.sources``): their reconnect handling, device lock and
capability probing stay theirs. TX reuses :class:`~m17link_vgw.radio.pluto.PlutoDevice` with RX off.
Half duplex as for the Pluto backend: RX blocks are discarded while the Pluto transmits, because the receiver a
few centimetres away hears the gateway's own signal.
"""
from __future__ import annotations

import asyncio
import threading
import time

import numpy as np

from ...config import Config
from ..base import Capabilities, ChannelState, Identity, RadioBackend, RadioError, RxFrame, TxFrame, TxResult
from ..pluto import TX_SCALE, PlutoDevice


def make_rx_source(cfg: Config, s=None):
    """``s``: the section with the rx_* settings (default [radio.split_sdr]; the rsp1b backend passes its own)."""
    from m17link_sdr import sources
    s = s or cfg.radio.split_sdr
    centre = cfg.radio.frequency_hz - s.rx_lo_offset_hz
    if s.rx_source == "sdrconnect":
        host, port = "127.0.0.1", 5454
        if s.rx_args:
            h, _, p = s.rx_args.replace("ws://", "").partition(":")
            host, port = h or host, int(p or port)
        return sources.SdrConnectSource(host, port, rate=s.rx_sample_rate, centre_hz=centre, control=True)
    if s.rx_source == "soapy":
        return sources.SoapySource(s.rx_args or "driver=sdrplay", rate=s.rx_sample_rate, centre_hz=centre,
                                   gain_db=s.rx_gain_db, ppm=s.rx_ppm or None)
    if s.rx_source == "file":
        return sources.FileSource(s.rx_file, centre_hz=None, realtime=True)
    if s.rx_source == "synthetic":
        return sources.SyntheticSource([{"kind": "sms", "text": "split SDR synthetic", "src": "N0CALL"}],
                                       rate=s.rx_sample_rate, offset_hz=s.rx_lo_offset_hz, centre_hz=centre,
                                       realtime=True, repeat=True)
    raise RadioError(f"unknown rx_source {s.rx_source}")



def _vd_repeats(cfg) -> str:
    """"report" (a repeated text is delivered so it is acknowledged again) only when reliable messaging may use this backend."""
    r = cfg.messaging.reliable
    return "report" if r.enabled and r.allow_physical else "suppress"


class SplitSdrBackend(RadioBackend):
    kind = "split_sdr"
    physical = True

    def __init__(self, cfg: Config, rx_source_factory=None):
        super().__init__()
        self.cfg = cfg
        self.rx_factory = rx_source_factory or (lambda: make_rx_source(cfg))
        self.tx = PlutoDevice(cfg, rx=False)
        self.src = None
        self.demod = None
        self.mod = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._txing = threading.Event()
        self._tx_lock = threading.Lock()
        self.tx_state = "closed"
        self.tx_error = ""
        s = cfg.radio.split_sdr
        self.config_values = {"frequency_hz": cfg.radio.frequency_hz, "rx_source": s.rx_source,
                              "tx_attenuation_db": cfg.radio.pluto.tx_attenuation_db,
                              "tx_freq_correction_hz": cfg.radio.pluto.tx_freq_correction_hz}

    def identity(self) -> Identity:
        return Identity("split_sdr", True, model=f"RX {self.cfg.radio.split_sdr.rx_source} + TX ADALM-PLUTO",
                        driver="m17link_sdr + pyadi-iio", detail={"tx": dict(self.tx.info), "tx_state": self.tx_state,
                                                                    "rx_kind": getattr(self.src, "kind", None)})

    def capabilities(self) -> Capabilities:
        tx = self.tx_state == "open"
        from ..modem import physical_reliable_capability
        owner, why = physical_reliable_capability(self.cfg, tx and self.mod is not None, self.demod)
        return Capabilities(reliable_owner=owner, reliable_reason=why, rx_packet=True, tx_packet=tx, tx_telemetry=tx, rx_voice=True, tx_voice=tx, voice_modes=(3200, 1600),
                            rx_location=True, channel_occupancy=True, signal_quality=True, frequency_control=False,
                            gain_control=False, tx_power_control=tx, frequency_correction=tx)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop.clear()
        from ..modem import M17Demodulator, M17Modulator, receiver_fallback
        s = self.cfg.radio.split_sdr
        self.demod = M17Demodulator(s.rx_sample_rate, s.rx_lo_offset_hz, self._emit,
                                    frequency_hz=self.cfg.radio.frequency_hz, receiver=self.cfg.radio.receiver,
                                    on_fallback=receiver_fallback,
                                    floor_estimator=self.cfg.radio.floor_estimator,
                                    vd_repeats=_vd_repeats(self.cfg))
        self.mod = M17Modulator(self.cfg.radio.pluto.sample_rate, 0.0, self.cfg.radio.can)
        try:
            await asyncio.to_thread(self.tx.open)
            self.tx_state = "open"
        except RadioError as e:
            self.tx_state, self.tx_error = "unavailable", str(e)
        self._thread = threading.Thread(target=self._run, name="split-rx", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()
        if self._thread:
            await asyncio.to_thread(self._thread.join, 5)
        self._thread = None
        with self._tx_lock:
            self.tx.close()
        if self.demod:
            self.demod.close()
        self.set_state("stopped")

    def _emit(self, f: RxFrame) -> None:
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _state(self, s: str, d: str = "") -> None:
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self.set_state, s, d)

    def _run(self) -> None:
        backoff = self.cfg.radio.reconnect_backoff_s
        while not self._stop.is_set():
            try:
                self._state("connecting")
                self.src = self.rx_factory()
                self.src.open()
                self._state("connected", "" if self.tx_state == "open" else f"RX only: {self.tx_error}")
                backoff = self.cfg.radio.reconnect_backoff_s
                while not self._stop.is_set():
                    b = self.src.read(timeout=1.0)
                    if b is None:
                        continue
                    if self._txing.is_set():
                        self.demod.blank(len(b.z))
                        continue
                    self.demod.feed(np.asarray(b.z, dtype=np.complex64))
            except Exception as e:  # noqa: BLE001
                self.counters["reconnects"] += 1
                self._state("reconnecting", f"RX: {type(e).__name__}: {e}")
            try:
                if self.src is not None:
                    self.src.close()
            except Exception:  # noqa: BLE001
                pass
            if self._stop.wait(backoff):
                return
            backoff = min(self.cfg.radio.reconnect_backoff_max_s, backoff * 2)

    def channel_state(self) -> ChannelState:
        """Listen before talk (G1): unknown unless the receiver runs and has measured the channel recently."""
        d = self.demod
        if d is None or self.state not in ("connected", "rx", "tx"):
            return ChannelState(None, "none", detail=f"the split-SDR receiver is not running ({self.state})")
        return d.channel_state()

    def device_tx_ready(self) -> tuple[bool, str]:
        return (True, "") if self.tx_state == "open" else (False, f"Pluto TX unavailable: {self.tx_error}")

    async def transmit(self, frame: TxFrame) -> TxResult:
        if not self.cfg.radio.tx_enabled:
            return TxResult(False, time.time(), time.time(), 0.0, "radio.tx_enabled is false")
        if self.tx_state != "open":
            return TxResult(False, time.time(), time.time(), 0.0, f"Pluto TX unavailable: {self.tx_error}")
        if frame.kind not in ("text", "voice", "ack", "telemetry"):
            return TxResult(False, time.time(), time.time(), 0.0, f"cannot transmit {frame.kind}")
        try:
            z = self.mod.iq(self.mod.frame_baseband(frame))
        except ValueError as e:
            return TxResult(False, time.time(), time.time(), 0.0, f"rejected: {e}")
        rate = self.cfg.radio.pluto.sample_rate
        from ..modem import ramp_burst
        pad = int(rate * 0.05)
        iq = np.zeros(len(z) + 2 * pad, np.complex64)
        iq[pad:pad + len(z)] = z
        del z
        self.last_tx_edges = ramp_burst(iq, pad, len(iq) - 2 * pad, rate)    # G5
        iq *= np.float32(TX_SCALE)
        dur = len(iq) / rate
        t0 = time.time()
        prev = self.state
        self._txing.set()
        self.set_state("tx")
        try:
            def _go():
                with self._tx_lock:
                    self.tx.tx_burst(iq)
                time.sleep(dur + 0.05)
                with self._tx_lock:
                    self.tx.tx_idle()
            await asyncio.to_thread(_go)
            ok, detail = True, f"{len(iq)} samples sent ({dur:.2f} s)"
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"TX error: {e}"
            with self._tx_lock:
                try:
                    self.tx.tx_idle()
                except Exception:  # noqa: BLE001
                    pass
        finally:
            await asyncio.sleep(0.1)                # let the receiver settle before un-blanking
            self._txing.clear()
            self.set_state(prev if prev != "tx" else "connected")
        return TxResult(ok, t0, time.time(), dur if ok else 0.0, detail, evidence="iq_sent" if ok else "")

    async def configure(self, **values) -> dict:
        p = self.cfg.radio.pluto
        allowed = {"tx_attenuation_db", "tx_freq_correction_hz"}
        bad = set(values) - allowed
        if bad:
            raise RadioError(f"split_sdr does not support {', '.join(sorted(bad))} from the web application")
        if "tx_attenuation_db" in values:
            v = float(values["tx_attenuation_db"])
            if not -89.75 <= v <= 0:
                raise RadioError("tx_attenuation_db must be -89.75..0")
            p.tx_attenuation_db = v
        if "tx_freq_correction_hz" in values:
            v = int(values["tx_freq_correction_hz"])
            if abs(v) > 50_000:
                raise RadioError("tx_freq_correction_hz must be within ±50 kHz")
            p.tx_freq_correction_hz = v
            if self.tx.sdr is not None:
                with self._tx_lock:
                    self.tx.sdr.tx_lo = self.tx.tx_lo_hz
        self.config_values.update(values)
        return dict(self.config_values)

    def health(self) -> dict:
        h = super().health()
        h["tx_state"], h["tx_error"] = self.tx_state, self.tx_error
        if self.demod:
            h["modem"] = self.demod.counters()
        return h
