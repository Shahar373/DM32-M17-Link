# SPDX-License-Identifier: MIT
"""PlutoBackend: an ADALM-PLUTO (AD9364 configuration) as the gateway's own RF station, RX and TX, through
pyadi-iio / libiio. Status: IMPLEMENTED, HARDWARE_UNVERIFIED (tested against a fake ``adi`` module only).

This is the shape the operator's lab gateway proved (docs/architecture/EXPERIMENTAL_RF_GATEWAY.md on branch
claude/rc1-hw-validation-docs): the DM32 handheld runs stock RC1 and needs no host link; the Pluto receives and
transmits M17 over the air with the gateway's own callsign.

RX  rx_lo = frequency - lo_offset + rx_correction; the modem tunes +lo_offset digitally (the Pluto's DC spike and
    LO leakage stay outside the 9 kHz channel). A reader thread pulls buffers and feeds the SDR decoder.
TX  tx_lo = frequency + tx_correction; IQ from the C core modem at ``sample_rate``, scaled to 0.5 of full scale,
    padded with 50 ms of silence, sent as one non-cyclic buffer.
Half duplex: while transmitting, received buffers are dropped (the receiver hears our own signal otherwise).
Between transmissions the TX attenuation is set to its maximum (-89.75 dB) and the TX LO is powered down where the
driver allows it, so an idle gateway radiates as little as the hardware permits. Both are re-applied after every
transmission and at start, and the backend refuses ``transmit`` when ``radio.tx_enabled`` is false even though the
scheduler's TX gate already checked (defence in depth).

Frequency correction is per unit and comes from the configuration (``tx_freq_correction_hz``,
``rx_freq_correction_hz``). +3600 Hz was right for one Pluto in one experiment; it is not a default.
"""
from __future__ import annotations

import asyncio
import threading
import time

import numpy as np

from ...config import Config
from ..base import (CHANNEL_MAX_AGE_S, Capabilities, ChannelState, Identity, RadioBackend, RadioError, RxFrame, TxFrame,
                    TxResult)
from ..modem import receiver_fallback

TX_SCALE = 2 ** 14 * 0.5       # pyadi-iio expects ±2^14 for full scale on Pluto TX
CHANNEL_HALF_WIDTH_HZ = 7_000   # M17 occupies about +-7 kHz around its centre


def filter_edge_warning(rf_bandwidth_hz: int, lo_offset_hz: float) -> str:
    """A note when the channel sits near the analog filter's edge (below 2 x (|lo_offset| + 7 kHz)), or "".

    Not an error: the SDR session's RF_BANDWIDTH_REVIEW keeps the production default at 200 kHz until SDR-PL-04 is
    measured (a wider filter lets more nearby signals reach the AGC). The check is the SDR HAL's conservative one."""
    need = 2 * (abs(float(lo_offset_hz)) + CHANNEL_HALF_WIDTH_HZ)
    if rf_bandwidth_hz >= need:
        return ""
    return (f"rf_bandwidth {rf_bandwidth_hz} Hz is below 2 x (|lo_offset| + 7 kHz) = {int(need)} Hz: the channel is "
            "near the analog filter edge (kept by design until SDR-PL-04 is measured)")


RX_FULL_SCALE = 2 ** 11        # 12-bit ADC samples
IDLE_ATTEN = -89.75
AD9364_MIN_HZ, AD9364_MAX_HZ = 70_000_000, 6_000_000_000


def load_adi():
    try:
        import adi  # pyadi-iio
    except ImportError as e:
        raise RadioError("pyadi-iio is not installed (pip install pyadi-iio; apt install libiio0)") from e
    return adi



def _vd_repeats(cfg) -> str:
    """"report" (a repeated text is delivered so it is acknowledged again) only when reliable messaging may use this backend."""
    r = cfg.messaging.reliable
    return "report" if r.enabled and r.allow_physical else "suppress"


class PlutoDevice:
    """The device side: open, configure, read, write. Separate from the backend so the split-SDR backend reuses it
    for TX only."""

    def __init__(self, cfg: Config, rx: bool = True):
        self.cfg, self.p, self.r = cfg, cfg.radio.pluto, cfg.radio
        self.rx_enabled = rx
        self.sdr = None
        self.info: dict = {}

    def open(self) -> None:
        adi = load_adi()
        try:
            self.sdr = adi.Pluto(self.p.uri)
        except Exception as e:  # noqa: BLE001
            raise RadioError(f"cannot open Pluto at {self.p.uri}: {e}") from None
        s = self.sdr
        s.sample_rate = int(self.p.sample_rate)
        s.tx_rf_bandwidth = int(self.p.tx_rf_bandwidth_hz)
        s.tx_cyclic_buffer = False
        self.tx_idle()
        s.tx_lo = self.tx_lo_hz
        if self.rx_enabled:
            s.rx_rf_bandwidth = int(self.p.rx_rf_bandwidth_hz)
            s.rx_lo = self.rx_lo_hz
            s.gain_control_mode_chan0 = self.p.rx_gain_mode
            if self.p.rx_gain_mode == "manual":
                s.rx_hardwaregain_chan0 = float(self.p.rx_gain_db)
            s.rx_buffer_size = int(self.p.sample_rate * 0.05)      # 50 ms per buffer
        self.info = {"uri": self.p.uri, "sample_rate": int(self.p.sample_rate), "rx_lo": self.rx_lo_hz,
                     "tx_lo": self.tx_lo_hz}
        try:
            ctx = getattr(s, "ctx", None) or getattr(s, "_ctx", None)
            if ctx is not None:
                self.info["serial"] = ctx.attrs.get("hw_serial", "")
                self.info["firmware"] = ctx.attrs.get("fw_version", "")
                self.info["model"] = ctx.attrs.get("hw_model", "ADALM-PLUTO")
        except Exception:  # noqa: BLE001
            pass

    @property
    def rx_lo_hz(self) -> int:
        return int(self.r.frequency_hz - self.p.lo_offset_hz + self.p.rx_freq_correction_hz)

    @property
    def tx_lo_hz(self) -> int:
        return int(self.r.frequency_hz + self.p.tx_freq_correction_hz)

    def _tx_lo_power(self, on: bool) -> None:
        try:
            ch = self.sdr._ctrl.find_channel("altvoltage1", True)
            ch.attrs["powerdown"].value = "0" if on else "1"
        except Exception:  # noqa: BLE001  - not every driver exposes it; attenuation still applies
            pass

    def tx_idle(self) -> None:
        if self.sdr is None:
            return
        try:
            self.sdr.tx_destroy_buffer()
        except Exception:  # noqa: BLE001
            pass
        self.sdr.tx_hardwaregain_chan0 = IDLE_ATTEN
        self._tx_lo_power(False)

    def tx_burst(self, iq: np.ndarray, mark=None) -> None:
        """``mark(name)``: timing marks (measurement only): tx_configured before the driver call, iq_submitted after."""
        s = self.sdr
        self._tx_lo_power(True)
        s.tx_hardwaregain_chan0 = float(self.p.tx_attenuation_db)
        if mark:
            mark("tx_configured")
        s.tx(iq)
        if mark:
            mark("iq_submitted")

    def read(self) -> np.ndarray:
        return self.sdr.rx()

    def close(self) -> None:
        if self.sdr is not None:
            try:
                self.tx_idle()
            except Exception:  # noqa: BLE001
                pass
            try:
                self.sdr.rx_destroy_buffer()
            except Exception:  # noqa: BLE001
                pass
            self.sdr = None


# after a burst, RX stays blanked this long: buffers captured while the transmitter was still on (about 4 buffers)
POST_TX_GUARD_S = 0.2

class PlutoBackend(RadioBackend):
    kind = "pluto"
    physical = True

    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        f = cfg.radio.frequency_hz
        if not AD9364_MIN_HZ <= f <= AD9364_MAX_HZ:
            raise RadioError(f"{f} Hz is outside the AD9364 range")
        self.dev = PlutoDevice(cfg)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._txing = threading.Event()
        self._rx_guard_until = 0.0
        self._recovery = None                 # the TxTimeline of the last burst until the receiver is ready again
        self._last_tl = None                  # ... and until the first frame decoded after it
        self._lock = threading.Lock()
        self.demod = None
        self.mod = None
        self.level_dbfs: float | None = None
        self._last_rf = 0.0
        self.config_values = {"frequency_hz": f, "rx_gain_db": cfg.radio.pluto.rx_gain_db,
                              "tx_attenuation_db": cfg.radio.pluto.tx_attenuation_db,
                              "tx_freq_correction_hz": cfg.radio.pluto.tx_freq_correction_hz,
                              "rx_freq_correction_hz": cfg.radio.pluto.rx_freq_correction_hz}

    def identity(self) -> Identity:
        i = self.dev.info
        return Identity("pluto", True, model=i.get("model", "ADALM-PLUTO"), serial=i.get("serial", ""),
                        firmware=i.get("firmware", ""), driver="pyadi-iio", detail=dict(i))

    def capabilities(self) -> Capabilities:
        from ..modem import physical_reliable_capability
        owner, why = physical_reliable_capability(self.cfg, self.mod is not None, self.demod)
        return Capabilities(rx_packet=True, tx_packet=True, rx_voice=True, tx_voice=True, tx_telemetry=True,
                            voice_modes=(3200, 1600),
                            rx_location=True, channel_occupancy=True, signal_quality=True, frequency_control=True,
                            gain_control=True, tx_power_control=True, frequency_correction=True,
                            reliable_owner=owner, reliable_reason=why)

    # ---- life cycle -------------------------------------------------------------------------------------------
    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="pluto-rx", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t:
            await asyncio.to_thread(t.join, 5)
        self._thread = None
        with self._lock:
            self.dev.close()
        if self.demod:
            self.demod.close()
        self.set_state("stopped")

    def _emit(self, f: RxFrame) -> None:
        tl = self._last_tl
        if tl is not None and "first_decoded" not in tl.marks:
            tl.mark("first_decoded")
            self._last_tl = None
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _state(self, s: str, d: str = "") -> None:
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self.set_state, s, d)

    def _make_modem(self) -> None:
        from ..modem import M17Demodulator, M17Modulator
        p = self.cfg.radio.pluto
        self.mod = M17Modulator(p.sample_rate, 0.0, self.cfg.radio.can)
        if self.demod:
            self.demod.close()
        self.demod = M17Demodulator(p.sample_rate, p.lo_offset_hz, self._emit, frequency_hz=self.cfg.radio.frequency_hz,
                                    receiver=self.cfg.radio.receiver, on_fallback=receiver_fallback,
                                    floor_estimator=self.cfg.radio.floor_estimator,
                                    vd_repeats=_vd_repeats(self.cfg))

    def _run(self) -> None:
        backoff = self.cfg.radio.reconnect_backoff_s
        first = True
        while not self._stop.is_set():
            try:
                self._state("connecting" if first else "reconnecting")
                with self._lock:
                    self.dev.open()
                self._make_modem()
                self._state("connected")
                backoff = self.cfg.radio.reconnect_backoff_s
                first = False
                while not self._stop.is_set():
                    z = self.dev.read()
                    if self._txing.is_set() or time.monotonic() < self._rx_guard_until:
                        self.demod.blank(len(z))      # our own burst, and its tail still in the RX buffers
                        continue
                    z = (np.asarray(z, dtype=np.complex64) / np.float32(RX_FULL_SCALE)).astype(np.complex64)
                    self.demod.feed(z)
                    tl = self._recovery
                    if tl is not None:                 # timing only: how long after a burst the receiver is back
                        tl.mark("first_rx_buffer")
                        try:
                            cs = self.demod.channel_state()   # ready = a known, fresh verdict (busy or idle)
                            if cs.busy is not None and (cs.age_s is None or cs.age_s <= CHANNEL_MAX_AGE_S):
                                tl.mark("receiver_ready")
                                self._recovery = None
                        except Exception:  # noqa: BLE001
                            pass
                        if tl.marks.get("tx_done_est") and time.monotonic() - tl.marks["tx_done_est"] > 60:
                            self._recovery = None      # give up measuring after a minute
                    p = float(np.mean(np.abs(z) ** 2)) if len(z) else 0.0
                    self.level_dbfs = round(10 * np.log10(p + 1e-12), 1)
            except RadioError as e:
                self.counters["reconnects"] += 0 if first else 1
                self._state("unavailable" if "not installed" in str(e) else "reconnecting", str(e))
                if "not installed" in str(e):
                    return
            except Exception as e:  # noqa: BLE001
                self._state("reconnecting", f"{type(e).__name__}: {e}")
            with self._lock:
                self.dev.close()
            if self._stop.wait(backoff):
                return
            backoff = min(self.cfg.radio.reconnect_backoff_max_s, backoff * 2)
            first = False

    # ---- TX -----------------------------------------------------------------------------------------------------
    def channel_state(self) -> ChannelState:
        """Listen before talk (G1): unknown unless the receiver runs and has measured the channel recently."""
        d = self.demod
        if d is None or self.state not in ("connected", "rx", "tx"):
            return ChannelState(None, "none", detail=f"the Pluto receiver is not running ({self.state})")
        return d.channel_state()

    def _baseband(self, frame: TxFrame) -> np.ndarray:
        return self.mod.frame_baseband(frame)

    def _iq_for(self, frame: TxFrame, bb: np.ndarray | None = None) -> np.ndarray:
        """The burst as Pluto TX samples: 50 ms of silence, the modulated frame, 50 ms of silence, scaled; the
        carrier's edges are ramped (2 ms raised cosine, m17link_sdr shape(), G5) when that m17link_sdr has it. Built
        in one preallocated complex64 array (no full-length temporary copies)."""
        from ..modem import fm_iq, fm_samples, ramp_burst
        if bb is None:
            bb = self._baseband(frame)
        rate = self.cfg.radio.pluto.sample_rate
        pad = int(rate * 0.05)
        n = fm_samples(len(bb), rate)
        out = np.zeros(n + 2 * pad, np.complex64)
        fm_iq(bb, rate, self.mod.offset_hz, out=out[pad:pad + n])
        self.last_tx_edges = ramp_burst(out, pad, n, rate)      # G5: raised-cosine edges inside the padding
        out *= np.float32(TX_SCALE)
        return out

    def iq_mb(self, n_baseband: int) -> float:
        from ..modem import fm_samples
        rate = self.cfg.radio.pluto.sample_rate
        return (fm_samples(n_baseband, rate) + 2 * int(rate * 0.05)) * 8 / 1e6

    async def transmit(self, frame: TxFrame) -> TxResult:
        def fail(why: str) -> TxResult:
            return TxResult(False, time.time(), time.time(), 0.0, why)
        if not self.cfg.radio.tx_enabled:
            return fail("radio.tx_enabled is false")
        if frame.kind not in ("text", "voice", "ack", "telemetry"):
            return fail(f"unsupported: the Pluto backend transmits text, VD receipts and voice, not {frame.kind}")
        if self.state not in ("connected", "rx") or self.mod is None:
            return fail(f"Pluto not ready ({self.state})")
        frame.mark("encode_start")
        try:
            bb = await asyncio.to_thread(self._baseband, frame)
        except ValueError as e:                  # too long, empty voice, bad mode: refused before anything keys
            return fail(f"rejected: {e}")
        mb = self.iq_mb(len(bb))
        if mb > self.cfg.radio.pluto.max_tx_iq_mb:
            return fail(f"rejected: this burst needs {mb:.0f} MB of IQ at {self.cfg.radio.pluto.sample_rate} S/s, "
                        f"more than radio.pluto.max_tx_iq_mb ({self.cfg.radio.pluto.max_tx_iq_mb} MB); lower the "
                        "sample rate or voice.max_seconds")
        try:
            iq = await asyncio.to_thread(self._iq_for, frame, bb)
        except (ValueError, MemoryError) as e:
            return fail(f"rejected: {type(e).__name__}: {e}")
        dur = len(iq) / self.cfg.radio.pluto.sample_rate
        frame.mark("encode_done")
        tl = frame.timeline
        if tl is not None:
            tl.waveform_s, tl.samples, tl.sample_rate = dur, len(iq), float(self.cfg.radio.pluto.sample_rate)
        t0 = time.time()
        self._txing.set()
        frame.mark("rx_suspended")
        self.set_state("tx")
        try:
            def _go():
                with self._lock:
                    self.dev.tx_burst(iq, frame.mark)
                time.sleep(dur + 0.05)
                frame.mark("tx_done_est")
                with self._lock:
                    self.dev.tx_idle()
                frame.mark("tx_cleanup_done")
                frame.mark("rx_configured")      # the receive path is not reconfigured by the gateway
            await asyncio.to_thread(_go)
            ok, detail = True, f"{len(iq)} samples sent ({dur:.2f} s)"
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"TX error: {e}"
            with self._lock:
                try:
                    self.dev.tx_idle()
                except Exception:  # noqa: BLE001
                    pass
        finally:
            self._rx_guard_until = time.monotonic() + POST_TX_GUARD_S
            if tl is not None:
                self._last_tl = tl
                self._recovery = tl             # first_rx_buffer, receiver_ready, first_decoded: the RX thread
            self._txing.clear()
            self.set_state("connected" if self.dev.sdr is not None else "reconnecting")
        return TxResult(ok, t0, time.time(), dur if ok else 0.0, detail, evidence="iq_sent" if ok else "")

    async def configure(self, **values) -> dict:
        p = self.cfg.radio.pluto
        allowed = {"frequency_hz", "rx_gain_db", "tx_attenuation_db", "tx_freq_correction_hz", "rx_freq_correction_hz"}
        bad = set(values) - allowed
        if bad:
            raise RadioError(f"pluto does not support {', '.join(sorted(bad))}")
        if "frequency_hz" in values:
            f = int(values["frequency_hz"])
            if not AD9364_MIN_HZ <= f <= AD9364_MAX_HZ:
                raise RadioError("frequency outside the AD9364 range")
            self.cfg.radio.frequency_hz = f
        if "tx_attenuation_db" in values:
            v = float(values["tx_attenuation_db"])
            if not -89.75 <= v <= 0:
                raise RadioError("tx_attenuation_db must be -89.75..0")
            p.tx_attenuation_db = v
        if "rx_gain_db" in values:
            p.rx_gain_db = float(values["rx_gain_db"])
        for k in ("tx_freq_correction_hz", "rx_freq_correction_hz"):
            if k in values:
                v = int(values[k])
                if abs(v) > 50_000:
                    raise RadioError(f"{k} must be within ±50 kHz")
                setattr(p, k, v)
        s = self.dev.sdr
        if s is not None:
            with self._lock:
                s.rx_lo = self.dev.rx_lo_hz
                s.tx_lo = self.dev.tx_lo_hz
                if p.rx_gain_mode == "manual":
                    s.rx_hardwaregain_chan0 = float(p.rx_gain_db)
                if self.demod is not None and ("rx_gain_db" in values):
                    self.demod.notify_gain_change()       # the SDR receiver relearns its noise floor (UNKNOWN meanwhile)
        self.config_values.update(values)
        return dict(self.config_values)

    def health(self) -> dict:
        h = super().health()
        h["level_dbfs"] = self.level_dbfs
        h["rx_lo"], h["tx_lo"] = self.dev.rx_lo_hz, self.dev.tx_lo_hz
        if self.demod:
            h["modem"] = self.demod.counters()
        return h
