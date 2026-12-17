# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""A hardware-independent fake of the pyadi-iio ``adi.Pluto`` surface, with fault injection.

It implements the attributes and methods that ``m17link_sdr.hw.pluto`` and the gateway's ``PlutoDevice`` use, and
the IIO attributes they read (``ctx.attrs``, ``_ctrl.find_channel(...).attrs[...]``). Values are validated against the
documented AD9363/AD9364 limits (ADI AD9361/AD9363/AD9364 data sheets and the PlutoSDR wiki), not against a measured
device: a configuration that passes here may still be refused by a real unit, and the reverse.

Received samples come from a pluggable *signal* (default: complex noise) scaled to the 12-bit ADC (+-2^11) the
way pyadi-iio returns them (complex128 of integer values). Every ``tx()`` call is recorded in ``FakeDevice.tx_log``,
so tests can prove that nothing was transmitted. Nothing here touches hardware or the network.

Use::

    dev = FakeDevice(signal=ArraySignal(iq), faults=Faults(disconnect_after_reads=5))
    adi = fake_adi_module(dev)          # an object with a ``Pluto`` class, like ``import adi``
    radio = PlutoRadio(cfg, adi_module=adi)

``install_fake_adi(dev)`` puts the same module object into ``sys.modules["adi"]`` (and returns a function that
restores the previous entry), so code that does ``import adi`` itself (the gateway's ``load_adi``) gets the fake.
"""
from __future__ import annotations

import dataclasses
import errno
import sys
import types
import weakref
from typing import Callable

import numpy as np

ADC_FULL_SCALE = 2 ** 11
DAC_FULL_SCALE = 2 ** 14

# Documented limits (assumed, not measured). AD9363 is what a stock Pluto Rev.C reports; AD9364 is the common
# "expanded" configuration (fw_setenv attr_name compatible / attr_val ad9364), which the operator's unit runs.
LIMITS = {
    "AD9363": {"lo": (325_000_000, 3_800_000_000), "rate": (520_834, 20_000_000), "bw": (200_000, 20_000_000)},
    "AD9364": {"lo": (70_000_000, 6_000_000_000), "rate": (520_834, 61_440_000), "bw": (200_000, 56_000_000)},
}
FIR_MIN_RATE = 65_105            # with the FIR decimating by 8 (pyadi-iio / libad9361 helper); a capability flag
RX_GAIN_RANGE = (-3.0, 71.0)     # manual gain at the low band; the real range narrows with frequency
TX_ATTEN_RANGE = (-89.75, 0.0)
GAIN_MODES = ("manual", "slow_attack", "fast_attack", "hybrid")

DEFAULTS = {"sample_rate": 30_720_000, "rx_lo": 2_400_000_000, "tx_lo": 2_450_000_000,
            "rx_rf_bandwidth": 18_000_000, "tx_rf_bandwidth": 18_000_000, "gain_control_mode_chan0": "slow_attack",
            "rx_hardwaregain_chan0": 71.0, "tx_hardwaregain_chan0": -10.0, "rx_buffer_size": 1024,
            "tx_cyclic_buffer": False}


@dataclasses.dataclass
class Faults:
    """Fault injection. Read counts are per device (they survive reconnects) unless noted."""
    unavailable: bool = False                      # Pluto(uri) raises: nothing at that URI
    disconnect_after_reads: int | None = None      # the N+1-th rx() raises ENODEV; the device is then absent
    timeout_after_reads: int | None = None         # rx() number N+1 raises ETIMEDOUT (once)
    timeout_every: int | None = None               # every k-th rx() times out
    empty_reads: tuple[int, ...] = ()              # these rx() numbers (1-based) return an empty buffer
    partial_reads: tuple[int, ...] = ()            # these rx() numbers return a short buffer (a quarter)
    invalid_config: tuple[str, ...] = ()           # setting these attributes raises ValueError (EINVAL)
    reconnect_fail_times: int = 0                  # after a disconnect, this many opens fail before one succeeds
    buffer_alloc_fail: bool = False                # the first rx() of each open raises ENOMEM
    unexpected_reset_after_reads: int | None = None  # after N reads every attribute reverts to its power-on default
    tx_error: bool = False                         # tx() raises EIO
    nonfinite_at: tuple[int, ...] = ()             # these rx() numbers contain NaN (a broken driver/buffer)


class NoiseSignal:
    """Complex Gaussian noise of ``rms`` (full-scale units)."""

    def __init__(self, rms: float = 0.003, seed: int = 0):
        self.rms, self.rng = rms, np.random.default_rng(seed)

    def __call__(self, n: int, dev: "FakeDevice") -> np.ndarray:
        s = self.rms / np.sqrt(2)
        return self.rng.normal(0, s, n) + 1j * self.rng.normal(0, s, n)


class ArraySignal:
    """Deliver a prepared IQ array (full-scale units) buffer by buffer, then ``after`` (default: noise)."""

    def __init__(self, z: np.ndarray, after: Callable | None = None, loop: bool = False):
        self.z, self.i, self.loop = np.asarray(z, np.complex128), 0, loop
        self.after = after or NoiseSignal()

    @property
    def done(self) -> bool:
        return not self.loop and self.i >= len(self.z)

    def __call__(self, n: int, dev: "FakeDevice") -> np.ndarray:
        out = np.empty(0, np.complex128)
        while len(out) < n:
            if self.i >= len(self.z):
                if not self.loop:
                    return np.concatenate([out, self.after(n - len(out), dev)])
                self.i = 0
            k = min(n - len(out), len(self.z) - self.i)
            out = np.concatenate([out, self.z[self.i:self.i + k]])
            self.i += k
        return out


class _Attr:
    def __init__(self, get, set_=None):
        self._get, self._set = get, set_

    @property
    def value(self) -> str:
        return str(self._get())

    @value.setter
    def value(self, v) -> None:
        if self._set is None:
            raise OSError(errno.EACCES, "read-only attribute")
        self._set(v)


class _Channel:
    def __init__(self, attrs: dict):
        self.attrs = attrs


class _Ctrl:
    """The ad9361-phy device as pylibiio shows it (the few channels used)."""

    def __init__(self, dev: "FakeDevice"):
        self.dev = dev
        lim = dev.limits

        def pd_set(v):
            dev.tx_lo_powerdown = str(v).strip() == "1"

        self._ch = {
            ("altvoltage1", True): _Channel({"powerdown": _Attr(lambda: "1" if dev.tx_lo_powerdown else "0", pd_set),
                                             "frequency_available": _Attr(lambda: f"[{lim['lo'][0]} 1 {lim['lo'][1]}]")}),
            ("altvoltage0", True): _Channel({"frequency_available": _Attr(lambda: f"[{lim['lo'][0]} 1 {lim['lo'][1]}]")}),
            ("voltage0", False): _Channel({
                "sampling_frequency_available": _Attr(lambda: f"[{dev.reported_min_rate or dev.min_rate} 1 {lim['rate'][1]}]"),
                "rf_bandwidth_available": _Attr(lambda: f"[{lim['bw'][0]} 1 {lim['bw'][1]}]"),
                "hardwaregain_available": _Attr(lambda: f"[{RX_GAIN_RANGE[0]:g} 1 {RX_GAIN_RANGE[1]:g}]")}),
            ("temp0", False): _Channel({"input": _Attr(lambda: str(int(dev.temperature_c * 1000)))}),
        }

    def find_channel(self, name: str, output: bool = False):
        return self._ch.get((name, output))


class _Ctx:
    def __init__(self, dev: "FakeDevice"):
        self.attrs = {"hw_model": dev.model, "hw_serial": dev.serial, "fw_version": dev.fw_version,
                      "ad9361-phy,model": dev.chip, "uri": dev.uri or ""}
        self.name = "fake"


class FakeDevice:
    """The physical unit being faked; it outlives every ``Pluto`` handle opened on it (state survives reconnect)."""

    def __init__(self, *, signal: Callable | None = None, faults: Faults | None = None, chip: str = "AD9364",
                 serial: str = "FAKE0000000000000001", fw_version: str = "v0.38-fake", fir_low_rates: bool = False,
                 temperature_c: float = 38.5, uri: str = "usb:fake"):
        self.signal = signal or NoiseSignal()
        self.faults = faults or Faults()
        self.chip = chip
        self.limits = LIMITS[chip]
        self.model = f"Analog Devices PlutoSDR Rev.C (Z7010-{chip}) [FAKE]"
        self.serial, self.fw_version, self.uri = serial, fw_version, uri
        self.fir_low_rates = fir_low_rates
        self.min_rate = FIR_MIN_RATE if fir_low_rates else self.limits["rate"][0]
        self.reported_min_rate: int | None = None     # what sampling_frequency_available lists (a real Pluto: 2083333 without a FIR)
        self.temperature_c = temperature_c
        self.present = True
        self.reconnect_fails_left = 0
        self.attrs = dict(DEFAULTS)
        self.tx_lo_powerdown = False
        self.reads = 0
        self.opens = 0
        self.open_failures = 0
        self.tx_log: list[dict] = []
        self.rx_buffers_live = 0
        self.tx_buffers_live = 0
        self.set_log: list[tuple[str, object]] = []
        self._handles: weakref.WeakSet = weakref.WeakSet()
        self.reset_count = 0

    @property
    def live_handles(self) -> int:
        return len(self._handles)

    # called by FakePluto
    def _open(self, h: "FakePluto") -> None:
        if self.faults.unavailable:
            self.open_failures += 1
            raise OSError(errno.ENOENT, f"No such device: {self.uri} (fake: unavailable)")
        if not self.present:
            if self.reconnect_fails_left > 0:
                self.reconnect_fails_left -= 1
                self.open_failures += 1
                raise OSError(errno.ENODEV, "No such device (fake: reconnect refused)")
            self.present = True
        self.opens += 1
        self._handles.add(h)

    def _disconnect(self) -> None:
        self.present = False
        self.reconnect_fails_left = self.faults.reconnect_fail_times
        self.faults.disconnect_after_reads = None       # one disconnect per configured fault

    def _power_on_reset(self) -> None:
        self.attrs = dict(DEFAULTS)
        self.tx_lo_powerdown = False
        self.reset_count += 1


class FakePluto:
    """Stands in for ``adi.Pluto``. Attribute writes are validated like the driver would (approximately)."""

    def __init__(self, uri: str = "", *, _device: FakeDevice):
        object.__setattr__(self, "_dev", _device)
        object.__setattr__(self, "uri", uri)
        object.__setattr__(self, "_closed", False)
        object.__setattr__(self, "_first_rx", True)
        _device._open(self)
        object.__setattr__(self, "ctx", _Ctx(_device))
        object.__setattr__(self, "_ctrl", _Ctrl(_device))

    # ---- attributes ---------------------------------------------------------------------------------------------
    def __getattr__(self, name):
        d = object.__getattribute__(self, "_dev")
        if name in d.attrs:
            self._alive()
            return d.attrs[name]
        raise AttributeError(name)

    def __setattr__(self, name, value):
        d = self._dev
        if name not in DEFAULTS:
            object.__setattr__(self, name, value)
            return
        self._alive()
        if name in d.faults.invalid_config:
            raise ValueError(f"[Errno {errno.EINVAL}] Invalid argument: {name} (fake: invalid_config)")
        lim = d.limits
        v = value
        if name == "sample_rate":
            v = int(value)
            if not d.min_rate <= v <= lim["rate"][1]:
                raise ValueError(f"[Errno {errno.EINVAL}] sample_rate {v} outside {d.min_rate}..{lim['rate'][1]}")
        elif name in ("rx_lo", "tx_lo"):
            v = int(value)
            if not lim["lo"][0] <= v <= lim["lo"][1]:
                raise ValueError(f"[Errno {errno.EINVAL}] {name} {v} outside {lim['lo'][0]}..{lim['lo'][1]} ({d.chip})")
        elif name in ("rx_rf_bandwidth", "tx_rf_bandwidth"):
            v = int(value)
            if not lim["bw"][0] <= v <= lim["bw"][1]:
                raise ValueError(f"[Errno {errno.EINVAL}] {name} {v} outside {lim['bw'][0]}..{lim['bw'][1]}")
        elif name == "rx_hardwaregain_chan0":
            v = float(value)
            if d.attrs["gain_control_mode_chan0"] != "manual":
                raise ValueError(f"[Errno {errno.EPERM}] rx gain is set by the AGC (mode "
                                 f"{d.attrs['gain_control_mode_chan0']})")
            if not RX_GAIN_RANGE[0] <= v <= RX_GAIN_RANGE[1]:
                raise ValueError(f"[Errno {errno.EINVAL}] rx gain {v} outside {RX_GAIN_RANGE}")
        elif name == "tx_hardwaregain_chan0":
            v = float(value)
            if not TX_ATTEN_RANGE[0] <= v <= TX_ATTEN_RANGE[1]:
                raise ValueError(f"[Errno {errno.EINVAL}] tx attenuation {v} outside {TX_ATTEN_RANGE}")
            v = round(v * 4) / 4                    # 0.25 dB steps
        elif name == "gain_control_mode_chan0":
            if value not in GAIN_MODES:
                raise ValueError(f"[Errno {errno.EINVAL}] gain mode {value!r}")
        elif name == "rx_buffer_size":
            v = int(value)
            if v <= 0 or v > 16 * 1024 * 1024:
                raise ValueError(f"[Errno {errno.EINVAL}] rx_buffer_size {v}")
        elif name == "tx_cyclic_buffer":
            v = bool(value)
        d.attrs[name] = v
        d.set_log.append((name, v))

    def _alive(self) -> None:
        if self._closed:
            raise OSError(errno.EBADF, "handle closed")
        if not self._dev.present:
            raise OSError(errno.ENODEV, "No such device")

    # ---- streaming ------------------------------------------------------------------------------------------------
    def rx(self) -> np.ndarray:
        d, f = self._dev, self._dev.faults
        self._alive()
        if self._first_rx:
            object.__setattr__(self, "_first_rx", False)
            if f.buffer_alloc_fail:
                raise OSError(errno.ENOMEM, "Cannot allocate memory (fake: buffer allocation failed)")
            d.rx_buffers_live = 1
        d.reads += 1
        k = d.reads
        if f.disconnect_after_reads is not None and k > f.disconnect_after_reads:
            d._disconnect()
            raise OSError(errno.ENODEV, "No such device")
        if f.timeout_after_reads is not None and k == f.timeout_after_reads + 1:
            raise TimeoutError(errno.ETIMEDOUT, "Connection timed out")
        if f.timeout_every and k % f.timeout_every == 0:
            raise TimeoutError(errno.ETIMEDOUT, "Connection timed out")
        if f.unexpected_reset_after_reads is not None and k == f.unexpected_reset_after_reads + 1:
            d._power_on_reset()
        n = int(d.attrs["rx_buffer_size"])
        if k in f.empty_reads:
            return np.zeros(0, np.complex128)
        if k in f.partial_reads:
            n = max(1, n // 4)
        z = np.asarray(d.signal(n, d), np.complex128)[:n]
        x = np.clip(np.round(z.real * ADC_FULL_SCALE), -ADC_FULL_SCALE, ADC_FULL_SCALE - 1) + 1j * np.clip(
            np.round(z.imag * ADC_FULL_SCALE), -ADC_FULL_SCALE, ADC_FULL_SCALE - 1)
        if k in f.nonfinite_at:
            x[len(x) // 2] = np.nan
        return x

    def tx(self, data) -> None:
        d = self._dev
        self._alive()
        x = np.asarray(data)
        entry = {"samples": int(x.size), "tx_lo": d.attrs["tx_lo"], "attenuation_db": d.attrs["tx_hardwaregain_chan0"],
                 "cyclic": bool(d.attrs["tx_cyclic_buffer"]), "lo_powerdown": d.tx_lo_powerdown,
                 "peak": float(np.max(np.abs(x))) if x.size else 0.0}
        if d.faults.tx_error:
            entry["error"] = "EIO"
            d.tx_log.append(entry)
            raise OSError(errno.EIO, "Input/output error (fake: tx_error)")
        d.tx_log.append(entry)
        d.tx_buffers_live = 1

    def rx_destroy_buffer(self) -> None:
        self._dev.rx_buffers_live = 0
        object.__setattr__(self, "_first_rx", True)

    def tx_destroy_buffer(self) -> None:
        self._dev.tx_buffers_live = 0

    # pyadi-iio has no explicit close; tests and our HAL call this when present so handle leaks are visible
    def _fake_close(self) -> None:
        object.__setattr__(self, "_closed", True)
        self._dev._handles.discard(self)


def fake_adi_module(dev: FakeDevice) -> types.ModuleType:
    """A module object with a ``Pluto`` class bound to ``dev`` (what ``import adi`` would give)."""
    m = types.ModuleType("adi")
    m.__doc__ = "FAKE pyadi-iio (m17link_sdr.hw.fakeiio): no hardware"
    m.FAKE = True

    class Pluto(FakePluto):
        def __init__(self, uri: str = ""):
            super().__init__(uri, _device=dev)

    m.Pluto = Pluto
    m.device = dev
    return m


def install_fake_adi(dev: FakeDevice) -> Callable[[], None]:
    """Put a fake ``adi`` into ``sys.modules`` (for code that imports adi itself). Returns the undo function."""
    prev = sys.modules.get("adi")
    sys.modules["adi"] = fake_adi_module(dev)

    def restore() -> None:
        if prev is None:
            sys.modules.pop("adi", None)
        else:
            sys.modules["adi"] = prev
    return restore
