# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""ADALM-PLUTO hardware abstraction through pyadi-iio (``adi``), imported lazily.

Status: IMPLEMENTED, HOST_VERIFIED against ``fakeiio`` only. Not run against a physical Pluto (no hardware in the
development session). What a real unit accepts and how it behaves on USB is unverified until the operator's
SDR-PL-02/03 tests.

Design (relation to the gateway's ``radio/pluto`` ``PlutoDevice``): the same pyadi-iio calls in the same order, plus
what the gateway layer should not have to know: configuration validation against what the device reports, explicit
read accounting (short, empty, timed-out reads, gaps), bounded reconnect with back-off, power-on-reset detection,
a read-only inspection report and a transmit path that refuses unless explicitly allowed *and* armed.

RX  rx_lo = frequency - lo_offset + rx_correction (the DC spike and LO leakage stay outside the channel; the receiver
    tunes +lo_offset digitally). Samples are returned as complex64 normalised to the 12-bit ADC full scale (2^11).
TX  tx_lo = frequency + tx_correction. One non-cyclic buffer per call, scaled to 0.5 of the DAC's +-2^14 (pyadi-iio
    convention), refused if the normalised peak exceeds 1.0. The caller waits for the airtime and then calls
    ``tx_idle()`` (``halfduplex.HalfDuplexController`` does both).

Corrections come from a calibration profile (``PlutoConfig.from_profile``) and are applied here, at the LO, once.
The receiver's AFC (modem_rx.py) only measures and removes what is left; it never re-applies the profile.
"""
from __future__ import annotations

import dataclasses
import errno
import math
import re
import time
from typing import Any, Callable

import numpy as np

RX_FULL_SCALE = 2 ** 11          # 12-bit ADC; pyadi-iio returns integer-valued samples
TX_FULL_SCALE = 2 ** 14          # pyadi-iio expects +-2^14 for full scale on Pluto TX
TX_SCALE = 0.5 * TX_FULL_SCALE   # 6 dB below full scale, as the gateway
IDLE_ATTEN_DB = -89.75
MAX_CORRECTION_HZ = 50_000

# Documented fall-backs when the device does not report a range ("assumed" in capabilities()).
ASSUMED = {
    "AD9363": {"lo_hz": (325_000_000, 3_800_000_000), "sample_rate": (520_834, 20_000_000),
               "rf_bandwidth_hz": (200_000, 20_000_000)},
    "AD9364": {"lo_hz": (70_000_000, 6_000_000_000), "sample_rate": (520_834, 61_440_000),
               "rf_bandwidth_hz": (200_000, 56_000_000)},
}
# Sample-rate limits, kept apart on purpose (they are different things):
#   HARDWARE_MIN_RATE   documented theoretical minimum of the AD936x with the full decimating chain (65.105 kS/s). Not
#                       reachable through the pyadi-iio API selected here: never advertised as supported.
#   BASE_MIN_RATE       what the IIO driver of a Pluto without a loaded FIR lists in sampling_frequency_available
#                       (2 083 333 S/s on the Rev.C fw v0.32 of the first physical reception): a driver report, not a limit.
#   FIR_ASSISTED_MIN    BASE_MIN_RATE / 4 = 520 833 S/s: the lowest rate the 128-tap decimate-by-4 FIR that the pyadi-iio
#                       setter loads can reach (its ad9361_set_bb_rate() port).
#   API_MIN_RATE        what ``adi.ad936x.sample_rate`` accepts: it raises ValueError below 521e3 (checked in the source of
#                       pyadi-iio 0.0.17, the version on the Pi, and of 0.0.21). The lowest rate THIS code may select.
#   VERIFIED_RATES      rates actually received on hardware (operator-reported). Everything else is "unverified".
HARDWARE_MIN_RATE = 65_105
BASE_MIN_RATE = 2_083_333
FIR_ASSISTED_MIN = 520_834
API_MIN_RATE = 521_000
VERIFIED_RATES = (1_000_000,)
FIR_MIN_RATE = API_MIN_RATE      # backwards-compatible name: the lowest rate this layer will select (not 65 105)


def rate_status(rate: float, caps: dict | None = None) -> str:
    """'verified' (received on hardware), 'api_supported_unverified' (above the Python API minimum, never run on
    hardware), or 'unsupported' (below the API minimum / outside the reported maximum)."""
    hi = (caps or {}).get("sample_rate", {}).get("value", [0, 61_440_000])[1]
    if int(rate) in VERIFIED_RATES:
        return "verified"
    if API_MIN_RATE <= rate <= hi:
        return "api_supported_unverified"
    return "unsupported"


ASSUMED_RX_GAIN = (-3.0, 71.0)
ASSUMED_TX_ATTEN = (-89.75, 0.0)


class HwUnavailable(RuntimeError):
    """pyadi-iio / libiio is not installed, or no device answers at the URI."""


class HwError(RuntimeError):
    """The device failed in a way the layer could not recover from (configuration refused, device lost)."""


class TxInhibited(RuntimeError):
    """Transmission refused: not allowed, not armed, or the samples are unsafe."""


@dataclasses.dataclass
class PlutoConfig:
    uri: str = "usb:"
    frequency_hz: int = 433_475_000
    sample_rate: int = 1_000_000
    lo_offset_hz: int = 100_000
    rx_gain_mode: str = "slow_attack"
    rx_gain_db: float = 40.0
    tx_attenuation_db: float = -30.0
    rx_freq_correction_hz: int = 0          # from a calibration profile only; 0 means "not calibrated"
    tx_freq_correction_hz: int = 0
    # analog RF bandwidth (complex, total). 400 kHz keeps the channel at lo_offset 100 kHz +-7 kHz inside it; the
    # gateway uses 200 kHz, which puts the channel at the filter edge (unmeasured: SDR-PL-04 checks it)
    rf_bandwidth_hz: int = 400_000
    buffer_s: float = 0.05
    calibration: dict | None = None         # the profile the corrections came from (serial, timestamp, method...)

    @property
    def rx_lo_hz(self) -> int:
        return int(self.frequency_hz - self.lo_offset_hz + self.rx_freq_correction_hz)

    @property
    def tx_lo_hz(self) -> int:
        return int(self.frequency_hz + self.tx_freq_correction_hz)

    @property
    def buffer_samples(self) -> int:
        return max(1, int(round(self.sample_rate * self.buffer_s)))

    @classmethod
    def from_profile(cls, profile: dict | None, **kw) -> "PlutoConfig":
        """Corrections from a per-device calibration profile (``rx_correction_hz``, ``tx_correction_hz``; the rest is
        kept for the record). Without a profile both are 0: never a value measured on another unit."""
        cfg = cls(**kw)
        if profile:
            cfg.rx_freq_correction_hz = int(round(float(profile.get("rx_correction_hz", 0) or 0)))
            cfg.tx_freq_correction_hz = int(round(float(profile.get("tx_correction_hz", 0) or 0)))
            cfg.calibration = dict(profile)
        return cfg

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d.update(rx_lo_hz=self.rx_lo_hz, tx_lo_hz=self.tx_lo_hz, buffer_samples=self.buffer_samples)
        return d


# ---- capabilities ------------------------------------------------------------------------------------------------
def _range(text: str | None) -> tuple[float, float] | None:
    """'[70000000 1 6000000000]' -> (70e6, 6e9); a plain list -> (min, max)."""
    if not text:
        return None
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]
    if len(nums) == 3 and text.strip().startswith("["):
        return nums[0], nums[2]
    return (min(nums), max(nums)) if nums else None


def _attr(sdr, channel: str, output: bool, name: str) -> str | None:
    try:
        ch = sdr._ctrl.find_channel(channel, output)
        return ch.attrs[name].value if ch is not None else None
    except Exception:  # noqa: BLE001 - absent on some drivers / fakes
        return None


def capabilities(sdr) -> dict:
    """What the device reports, each field marked ``reported`` or ``assumed`` (documented limit)."""
    attrs = {}
    try:
        attrs = dict(getattr(sdr, "ctx").attrs)
    except Exception:  # noqa: BLE001
        pass
    model = attrs.get("hw_model", "")
    chip_attr = attrs.get("ad9361-phy,model", "")
    chip = "AD9364" if "9364" in chip_attr or "9364" in model else "AD9363" if ("9363" in model or "9363" in chip_attr) else "AD9364"
    a = ASSUMED[chip]
    out: dict[str, Any] = {"chip": {"value": chip, "source": "reported" if (chip_attr or "936" in model) else "assumed"}}

    def field(key, text, fallback):
        r = _range(text)
        out[key] = {"value": list(r) if r else list(fallback), "source": "reported" if r else "assumed"}

    field("lo_hz", _attr(sdr, "altvoltage0", True, "frequency_available"), a["lo_hz"])
    field("sample_rate", _attr(sdr, "voltage0", False, "sampling_frequency_available"), a["sample_rate"])
    reported_min = out["sample_rate"]["value"][0]
    sr = out["sample_rate"]
    sr["hardware_theoretical_min"] = HARDWARE_MIN_RATE      # documentation only, not reachable through this API
    sr["api_min"] = API_MIN_RATE
    sr["verified_rates"] = list(VERIFIED_RATES)
    if sr["source"] == "reported" and reported_min > a["sample_rate"][0]:
        # the attribute lists only the rates that need no FIR; the pyadi-iio setter loads a decimate-by-4 FIR and so
        # reaches down to API_MIN_RATE, not to the hardware minimum
        sr["reported_min"] = reported_min
        sr["value"][0] = max(API_MIN_RATE, FIR_ASSISTED_MIN)
        sr["source"] = "reported+fir(api)"
        sr["note"] = (f"the driver lists {reported_min:.0f} S/s as its minimum; the pyadi-iio setter engages a "
                      f"decimating FIR and accepts {API_MIN_RATE} S/s and above. The hardware's theoretical "
                      f"{HARDWARE_MIN_RATE} S/s is NOT reachable through this API. Only {list(VERIFIED_RATES)} S/s "
                      "has been received on hardware (operator-reported)")
    else:
        sr["value"][0] = max(sr["value"][0], API_MIN_RATE)      # the Python setter refuses lower rates anyway
    field("rf_bandwidth_hz", _attr(sdr, "voltage0", False, "rf_bandwidth_available"), a["rf_bandwidth_hz"])
    field("rx_gain_db", _attr(sdr, "voltage0", False, "hardwaregain_available"), ASSUMED_RX_GAIN)
    out["tx_attenuation_db"] = {"value": list(ASSUMED_TX_ATTEN), "step": 0.25, "source": "assumed"}
    t = _attr(sdr, "temp0", False, "input")
    out["temperature_c"] = {"value": round(float(t) / 1000, 1) if t else None, "source": "reported" if t else "unsupported"}
    out["tx_lo_powerdown"] = {"value": _attr(sdr, "altvoltage1", True, "powerdown") is not None,
                              "source": "reported"}
    out["fir_low_rates"] = {"value": "reported_min" in out["sample_rate"],
                            "source": out["sample_rate"]["source"]}
    out["overflow_reporting"] = {"value": False, "source": "assumed",
                                 "note": "pyadi-iio rx() does not report buffer overflows; gaps are inferred"}
    out["full_duplex"] = {"value": True, "source": "assumed",
                          "note": "the AD936x can; M17Link uses half duplex (halfduplex.py)"}
    return out


def validate(cfg: PlutoConfig, caps: dict | None = None) -> list[str]:
    """Problems with ``cfg`` against the capabilities (or the documented AD9364 limits). Empty list = acceptable."""
    caps = caps or {}

    def rng(key, fallback):
        return tuple(caps.get(key, {}).get("value") or fallback)

    p: list[str] = []
    lo = rng("lo_hz", ASSUMED["AD9364"]["lo_hz"])
    for name, v in (("rx_lo_hz", cfg.rx_lo_hz), ("tx_lo_hz", cfg.tx_lo_hz)):
        if not lo[0] <= v <= lo[1]:
            p.append(f"{name} {v} Hz outside the device range {lo[0]:.0f}..{lo[1]:.0f} Hz")
    sr = rng("sample_rate", ASSUMED["AD9364"]["sample_rate"])
    if not sr[0] <= cfg.sample_rate <= sr[1]:
        p.append(f"sample_rate {cfg.sample_rate} outside {sr[0]:.0f}..{sr[1]:.0f} S/s")
    bw = rng("rf_bandwidth_hz", ASSUMED["AD9364"]["rf_bandwidth_hz"])
    if not bw[0] <= cfg.rf_bandwidth_hz <= bw[1]:
        p.append(f"rf_bandwidth_hz {cfg.rf_bandwidth_hz} outside {bw[0]:.0f}..{bw[1]:.0f} Hz")
    if cfg.rx_gain_mode not in ("manual", "slow_attack", "fast_attack", "hybrid"):
        p.append(f"rx_gain_mode {cfg.rx_gain_mode!r} unknown")
    g = rng("rx_gain_db", ASSUMED_RX_GAIN)
    if cfg.rx_gain_mode == "manual" and not g[0] <= cfg.rx_gain_db <= g[1]:
        p.append(f"rx_gain_db {cfg.rx_gain_db} outside {g[0]:g}..{g[1]:g} dB")
    if not ASSUMED_TX_ATTEN[0] <= cfg.tx_attenuation_db <= ASSUMED_TX_ATTEN[1]:
        p.append(f"tx_attenuation_db {cfg.tx_attenuation_db} outside -89.75..0 dB")
    elif abs(cfg.tx_attenuation_db * 4 - round(cfg.tx_attenuation_db * 4)) > 1e-9:
        p.append(f"tx_attenuation_db {cfg.tx_attenuation_db} is not a multiple of 0.25 dB")
    if abs(cfg.lo_offset_hz) + 7_000 + 8_000 > cfg.sample_rate / 2:
        p.append(f"lo_offset_hz {cfg.lo_offset_hz} leaves the channel (+-7 kHz, +-8 kHz AFC range) outside the "
                 f"+-{cfg.sample_rate / 2:.0f} Hz band")
    if abs(cfg.lo_offset_hz) < 20_000:
        p.append(f"lo_offset_hz {cfg.lo_offset_hz} puts the channel within 20 kHz of the DC spike / LO leakage")
    if cfg.rf_bandwidth_hz < 2 * (abs(cfg.lo_offset_hz) + 7_000) and cfg.rf_bandwidth_hz < cfg.sample_rate:
        p.append(f"rf_bandwidth_hz {cfg.rf_bandwidth_hz} cuts the channel at lo_offset {cfg.lo_offset_hz} Hz")
    for name in ("rx_freq_correction_hz", "tx_freq_correction_hz"):
        if abs(getattr(cfg, name)) > MAX_CORRECTION_HZ:
            p.append(f"{name} {getattr(cfg, name)} beyond +-{MAX_CORRECTION_HZ} Hz")
    if cfg.buffer_s <= 0 or cfg.buffer_s > 1.0:
        p.append(f"buffer_s {cfg.buffer_s} outside (0, 1] s")
    return p


def discover(scan: Callable[[], dict] | None = None) -> dict:
    """IIO contexts visible to libiio (USB and network). Never raises: without pylibiio the list is empty and
    ``diagnostic`` says why."""
    try:
        if scan is None:
            import iio  # pylibiio
            scan = iio.scan_contexts
        found = scan() or {}
    except ImportError:
        return {"contexts": [], "diagnostic": "pylibiio (python3-libiio / pip pylibiio) is not installed"}
    except Exception as e:  # noqa: BLE001
        return {"contexts": [], "diagnostic": f"libiio scan failed: {type(e).__name__}: {e}"}
    ctx = [{"uri": u, "description": d, "pluto": "PlutoSDR" in str(d) or "ADALM" in str(d)} for u, d in found.items()]
    return {"contexts": ctx, "diagnostic": None if ctx else "no IIO context found (USB cable, udev rules, ip:)"}


def load_adi():
    try:
        import adi  # pyadi-iio
    except ImportError as e:
        raise HwUnavailable("pyadi-iio is not installed (pip install pyadi-iio; libiio from the OS)") from e
    return adi


# ---- the radio -----------------------------------------------------------------------------------------------------
_GONE = {errno.ENODEV, errno.ENXIO, errno.EPIPE, errno.EIO, errno.ENOENT, errno.EBADF, errno.ECONNRESET}


def _is_timeout(e: BaseException) -> bool:
    return isinstance(e, TimeoutError) or getattr(e, "errno", None) == errno.ETIMEDOUT


class PlutoRadio:
    """One Pluto: RX streaming with accounting and recovery, idle-safe TX. Not thread-safe by itself: the
    half-duplex controller serialises every call."""

    def __init__(self, cfg: PlutoConfig, *, adi_module=None, allow_tx: bool = False, max_reconnects: int = 5,
                 backoff_s: float = 0.5, backoff_max_s: float = 8.0, verify_every: int = 20, rx_only: bool = False,
                 sleep: Callable[[float], None] = time.sleep):
        self.cfg = cfg
        self._adi = adi_module
        self.rx_only = bool(rx_only)
        if self.rx_only and allow_tx:
            raise ValueError("rx_only and allow_tx are exclusive")
        self.allow_tx = bool(allow_tx)
        self.armed = False
        self.max_reconnects, self.backoff_s, self.backoff_max_s = max_reconnects, backoff_s, backoff_max_s
        self.verify_every = max(1, int(verify_every))
        self._sleep = sleep
        self.sdr = None
        self.caps: dict = {}
        self.info: dict = {}
        self.last_gap: str | None = None
        self.stats: dict[str, Any] = {"opens": 0, "reads": 0, "samples": 0, "short_reads": 0, "empty_reads": 0,
                                      "timeouts": 0, "errors": 0, "reconnects": 0, "reconnect_failures": 0,
                                      "gaps": 0, "config_resets": 0, "nonfinite_samples": 0, "idle_errors": 0,
                                      "tx_bursts": 0, "tx_samples": 0, "tx_refused": 0, "overflows": None,
                                      "last_error": ""}

    # ---- open / configure / close -------------------------------------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self.sdr is not None

    def _module(self):
        if self._adi is None:
            self._adi = load_adi()
        return self._adi

    def open(self) -> None:
        if self.sdr is not None:
            return
        adi = self._module()
        try:
            self.sdr = adi.Pluto(self.cfg.uri)
        except Exception as e:  # noqa: BLE001
            self.sdr = None
            raise HwUnavailable(f"cannot open Pluto at {self.cfg.uri}: {e}") from None
        self.stats["opens"] += 1
        try:
            self.caps = capabilities(self.sdr)
            problems = validate(self.cfg, self.caps)
            hard = [x for x in problems if "outside" in x or "unknown" in x or "beyond" in x or "multiple" in x]
            if hard:
                raise HwError("configuration refused: " + "; ".join(hard))
            self._configure()
        except Exception as e:
            self._release()
            if isinstance(e, HwError):
                raise
            raise HwError(f"configuration failed: {type(e).__name__}: {e}") from None
        attrs = {}
        try:
            attrs = dict(self.sdr.ctx.attrs)
        except Exception:  # noqa: BLE001
            pass
        self.info = {"uri": self.cfg.uri, "model": attrs.get("hw_model", "ADALM-PLUTO"),
                     "serial": attrs.get("hw_serial", ""), "firmware": attrs.get("fw_version", ""),
                     "driver": "pyadi-iio" if not getattr(self._adi, "FAKE", False) else "fakeiio",
                     "fake": bool(getattr(self._adi, "FAKE", False))}
        self.info["sample_rate_status"] = rate_status(self.cfg.sample_rate, self.caps)
        try:
            self.info["rate_readback"] = int(self.sdr.sample_rate)
            self.info["rx_lo_readback"] = int(self.sdr.rx_lo)
            self.info["rx_rf_bandwidth_readback"] = int(self.sdr.rx_rf_bandwidth)
        except Exception:  # noqa: BLE001
            pass
        cal = self.cfg.calibration or {}
        if cal.get("serial") and self.info["serial"] and cal["serial"] != self.info["serial"]:
            self.close()
            raise HwError(f"calibration profile is for serial {cal['serial']}, this unit is {self.info['serial']}")

    def _configure(self) -> None:
        s, c = self.sdr, self.cfg
        if not self.rx_only:                           # a receive-only radio never writes a TX attribute
            s.tx_cyclic_buffer = False
            self.tx_idle(strict=True)                  # TX idle before anything else is touched
        s.sample_rate = int(c.sample_rate)
        if not self.rx_only:
            s.tx_rf_bandwidth = int(c.rf_bandwidth_hz)
            s.tx_lo = c.tx_lo_hz
        s.rx_rf_bandwidth = int(c.rf_bandwidth_hz)
        s.rx_lo = c.rx_lo_hz
        s.gain_control_mode_chan0 = c.rx_gain_mode
        if c.rx_gain_mode == "manual":
            s.rx_hardwaregain_chan0 = float(c.rx_gain_db)
        s.rx_buffer_size = c.buffer_samples

    def _release(self) -> None:
        s, self.sdr = self.sdr, None
        self.armed = False
        if s is None:
            return
        if not self.rx_only:
            self._idle_on(s)
        try:
            s.rx_destroy_buffer()
        except Exception:  # noqa: BLE001
            pass
        close = getattr(s, "_fake_close", None)
        if close:
            close()

    def close(self) -> None:
        """Idempotent. TX is left idle, buffers destroyed, the handle dropped."""
        self._release()

    # ---- TX safety -------------------------------------------------------------------------------------------------------
    def _idle_on(self, s, strict: bool = False) -> None:
        steps = (lambda: s.tx_destroy_buffer(),
                 lambda: setattr(s, "tx_hardwaregain_chan0", IDLE_ATTEN_DB),
                 lambda: self._lo_power(s, False))
        for i, step in enumerate(steps):
            try:
                step()
            except Exception as e:  # noqa: BLE001
                self.stats["idle_errors"] += 1
                self.stats["last_error"] = f"tx idle: {e}"
                if strict and i == 1:          # the attenuation must take; the others are best effort
                    raise

    @staticmethod
    def _lo_power(s, on: bool) -> None:
        ch = s._ctrl.find_channel("altvoltage1", True)
        if ch is None:
            raise OSError(errno.ENOENT, "TX LO powerdown not exposed")
        ch.attrs["powerdown"].value = "0" if on else "1"

    def tx_idle(self, strict: bool = False) -> None:
        if self.sdr is not None and not self.rx_only:
            self._idle_on(self.sdr, strict)

    def arm(self) -> None:
        if self.rx_only or not self.allow_tx:
            self.stats["tx_refused"] += 1
            raise TxInhibited("this radio was created without allow_tx")
        self.armed = True

    def disarm(self) -> None:
        self.armed = False

    def transmit(self, iq: np.ndarray) -> dict:
        """Queue one non-cyclic burst. The caller waits for the airtime and then calls tx_idle()."""
        if not (self.allow_tx and self.armed):
            self.stats["tx_refused"] += 1
            raise TxInhibited("transmit refused: " + ("not allowed (allow_tx=False)" if not self.allow_tx
                                                      else "not armed"))
        if self.sdr is None:
            self.stats["tx_refused"] += 1
            raise HwError("transmit refused: device not open")
        x = np.asarray(iq)
        if x.size == 0 or not np.iscomplexobj(x):
            self.stats["tx_refused"] += 1
            raise TxInhibited("transmit refused: empty or not complex IQ")
        if not np.isfinite(x.view(np.float64) if x.dtype == np.complex128 else x.astype(np.complex64).view(np.float32)).all():
            self.stats["tx_refused"] += 1
            raise TxInhibited("transmit refused: non-finite samples")
        peak = float(np.max(np.abs(x)))
        if peak > 1.0:
            self.stats["tx_refused"] += 1
            raise TxInhibited(f"transmit refused: peak {peak:.3f} exceeds full scale (would clip)")
        s = self.sdr
        try:
            s.tx_cyclic_buffer = False
            s.tx_lo = self.cfg.tx_lo_hz
            self._lo_power(s, True)
            s.tx_hardwaregain_chan0 = float(self.cfg.tx_attenuation_db)
            s.tx((x * TX_SCALE).astype(np.complex64))
        except Exception:
            self._idle_on(s)
            self.stats["errors"] += 1
            raise
        self.stats["tx_bursts"] += 1
        self.stats["tx_samples"] += int(x.size)
        return {"samples": int(x.size), "airtime_s": x.size / self.cfg.sample_rate, "peak": round(peak, 4),
                "tx_lo_hz": self.cfg.tx_lo_hz, "attenuation_db": self.cfg.tx_attenuation_db}

    # ---- RX ----------------------------------------------------------------------------------------------------------------
    def _gap(self, why: str) -> None:
        self.last_gap = why
        self.stats["gaps"] += 1

    def read(self, timeout: float | None = None) -> np.ndarray:
        """One RX buffer as complex64 (full scale 1.0). Check ``last_gap`` after each call: when set, samples were
        lost or the device was reset/reconnected, and the receiver must call ``discontinuity``. Raises HwError when
        the device is lost and every reconnect attempt failed. (``timeout`` is accepted for API symmetry; pyadi-iio
        has no per-call timeout, libiio's context timeout applies.)"""
        self.last_gap = None
        if self.sdr is None:
            raise HwError("device not open")
        try:
            raw = self.sdr.rx()
        except Exception as e:  # noqa: BLE001
            if _is_timeout(e):
                self.stats["timeouts"] += 1
                self._gap("timeout")
                return np.zeros(0, np.complex64)
            self.stats["errors"] += 1
            self.stats["last_error"] = f"{type(e).__name__}: {e}"
            if getattr(e, "errno", None) == errno.ENOMEM:
                # buffer allocation failed: drop the buffer and try again on the next read
                try:
                    self.sdr.rx_destroy_buffer()
                except Exception:  # noqa: BLE001
                    pass
                self._gap("buffer_alloc_failed")
                return np.zeros(0, np.complex64)
            self._reconnect()
            return np.zeros(0, np.complex64)
        self.stats["reads"] += 1
        z = (np.asarray(raw).astype(np.complex64) / np.float32(RX_FULL_SCALE)).astype(np.complex64)
        bad = ~np.isfinite(z.real) | ~np.isfinite(z.imag)
        if bad.any():
            self.stats["nonfinite_samples"] += int(bad.sum())
            z = np.where(bad, np.complex64(0), z).astype(np.complex64)
        n = len(z)
        if n == 0:
            self.stats["empty_reads"] += 1
            self._gap("empty_buffer")
        elif n < self.cfg.buffer_samples:
            self.stats["short_reads"] += 1
            self._gap("short_read")
        self.stats["samples"] += n
        if self.stats["reads"] % self.verify_every == 0:
            self._verify()
        return z

    def _verify(self) -> None:
        """Detect a device that reset itself (attributes back at power-on values) and re-apply the configuration."""
        try:
            ok = int(self.sdr.rx_lo) == self.cfg.rx_lo_hz and int(self.sdr.sample_rate) == int(self.cfg.sample_rate)
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            return
        self.stats["config_resets"] += 1
        try:
            self._configure()
        except Exception as e:  # noqa: BLE001
            self.stats["errors"] += 1
            self.stats["last_error"] = f"reconfigure after reset: {e}"
            self._reconnect()
            return
        self._gap("device_reset")

    def _reconnect(self) -> None:
        self._release()
        delay = self.backoff_s
        for attempt in range(1, self.max_reconnects + 1):
            self._sleep(delay)
            try:
                self.open()
            except (HwUnavailable, HwError) as e:
                self.stats["reconnect_failures"] += 1
                self.stats["last_error"] = str(e)
                delay = min(self.backoff_max_s, delay * 2)
                continue
            self.stats["reconnects"] += 1
            self._gap("reconnect")
            return
        raise HwError(f"device lost; {self.max_reconnects} reconnect attempts failed ({self.stats['last_error']})")

    # ---- reports ---------------------------------------------------------------------------------------------------------
    def identity(self) -> dict:
        return dict(self.info) if self.info else {"uri": self.cfg.uri, "model": "", "serial": "", "firmware": "",
                                                  "driver": "pyadi-iio"}

    def temperature_c(self) -> float | None:
        if self.sdr is None:
            return None
        t = _attr(self.sdr, "temp0", False, "input")
        return round(float(t) / 1000, 1) if t else None

    def rx_gain_readback(self) -> float | None:
        """The receive gain the device reports now (dB; moves by itself under AGC). A read, never a write."""
        if self.sdr is None:
            return None
        try:
            return float(self.sdr.rx_hardwaregain_chan0)
        except Exception:  # noqa: BLE001
            return None

    def current_settings(self) -> dict:
        """The device's attributes as read back (not the requested ones)."""
        out = {}
        for k in ("sample_rate", "rx_lo", "tx_lo", "rx_rf_bandwidth", "tx_rf_bandwidth", "gain_control_mode_chan0",
                  "rx_hardwaregain_chan0", "tx_hardwaregain_chan0", "rx_buffer_size", "tx_cyclic_buffer"):
            try:
                out[k] = getattr(self.sdr, k)
            except Exception:  # noqa: BLE001
                out[k] = None
        return out


def inspect_report(uri: str | None, fake: bool = False, *, rx_seconds: float = 0.0, cfg: PlutoConfig | None = None,
                   adi_module=None) -> dict:
    """Read-only hardware inspection. Never transmits and never calls ``tx()``.

    With ``rx_seconds`` 0 (the default) nothing is written to the device: identity, capabilities and the current
    attributes are read. With ``rx_seconds`` > 0 the RX path is configured (and the TX path put into its idle state,
    which is a write) and that many seconds are read to report the level, clipping and read statistics."""
    rep: dict[str, Any] = {"label": "FAKE_DEVICE" if fake else "HARDWARE", "uri": uri or "", "transmitted": False}
    if fake and adi_module is None:
        from . import fakeiio
        adi_module = fakeiio.fake_adi_module(fakeiio.FakeDevice())
    try:
        adi = adi_module or load_adi()
    except HwUnavailable as e:
        rep.update(ok=False, error=str(e), discover=discover())
        return rep
    cfg = cfg or PlutoConfig(uri=uri or "usb:")
    if uri:
        cfg.uri = uri
    try:
        sdr = adi.Pluto(cfg.uri)
    except Exception as e:  # noqa: BLE001
        rep.update(ok=False, error=f"cannot open {cfg.uri}: {e}", discover=discover())
        return rep
    try:
        attrs = {}
        try:
            attrs = dict(sdr.ctx.attrs)
        except Exception:  # noqa: BLE001
            pass
        caps = capabilities(sdr)
        rep["identity"] = {"model": attrs.get("hw_model", ""), "serial": attrs.get("hw_serial", ""),
                           "firmware": attrs.get("fw_version", "")}
        rep["capabilities"] = caps
        rep["config_problems"] = validate(cfg, caps)
        probe = PlutoRadio(cfg, adi_module=adi)
        probe.sdr = sdr
        rep["settings_now"] = probe.current_settings()
        probe.sdr = None
    finally:
        close = getattr(sdr, "_fake_close", None)
        if close:
            close()
    if rx_seconds > 0 and not rep["config_problems"]:
        r = PlutoRadio(cfg, adi_module=adi, allow_tx=False)
        try:
            r.open()
            p, peak, clip, n = 0.0, 0.0, 0, 0
            t_end = rx_seconds * cfg.sample_rate
            while n < t_end:
                z = r.read()
                if len(z):
                    p += float(np.sum(np.abs(z) ** 2))
                    peak = max(peak, float(np.max(np.abs(z))))
                    clip += int(np.count_nonzero(np.abs(z.view(np.float32)) >= 0.999))
                    n += len(z)
                elif r.stats["reads"] + r.stats["timeouts"] + r.stats["errors"] > 10 * (t_end / cfg.buffer_samples + 1):
                    break
            rep["rx"] = {"samples": n, "rms_dbfs": round(10 * math.log10(p / max(1, n) + 1e-20), 1),
                         "peak_dbfs": round(20 * math.log10(peak + 1e-10), 1),
                         "clip_fraction": round(clip / max(1, 2 * n), 7), "stats": dict(r.stats),
                         "temperature_c": r.temperature_c(), "settings_after": r.current_settings()}
        except (HwError, HwUnavailable) as e:
            rep["rx"] = {"error": str(e)}
        finally:
            r.close()
    rep["ok"] = "error" not in rep and "error" not in rep.get("rx", {})
    return rep
