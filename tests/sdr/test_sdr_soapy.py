# SPDX-License-Identifier: MIT
"""SoapySDR / ADALM-Pluto receive path (brief B4) against a stand-in `SoapySDR` module that follows the SoapySDR
Python bindings' API (Device.enumerate, Device(args), get*Range, setupStream, readStream -> StreamResult.ret).
SYNTHETIC IQ; no hardware. It proves our use of that API, not the real driver."""
from __future__ import annotations

import pathlib
import sys
import types

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sdr"))

from m17link_sdr import config as CFG, decoder, sources, synth  # noqa: E402
from m17link_sdr.runner import ReceiverRun, make_source  # noqa: E402

RX, TX = 1, 0          # SoapySDR's SOAPY_SDR_RX / SOAPY_SDR_TX values


class _Range:
    def __init__(self, lo, hi):
        self.lo, self.hi = lo, hi

    def minimum(self):
        return self.lo

    def maximum(self):
        return self.hi


class _Result:
    def __init__(self, ret):
        self.ret, self.flags, self.timeNs = ret, 0, 0


def fake_soapy(iq: np.ndarray, *, overflow_at: int | None = None, busy: bool = False, devices=None):
    """A SoapySDR module serving iq once, Pluto-like ranges. Records every call."""
    m = types.ModuleType("SoapySDR")
    m.SOAPY_SDR_RX, m.SOAPY_SDR_TX, m.SOAPY_SDR_CF32 = RX, TX, "CF32"
    m.SOAPY_SDR_TIMEOUT, m.SOAPY_SDR_OVERFLOW = -1, -4
    m.errToStr = lambda c: {-1: "TIMEOUT", -4: "OVERFLOW", -5: "NOT_SUPPORTED"}.get(c, "?")
    m.calls = []
    devs = [{"driver": "plutosdr", "label": "PlutoSDR #0", "serial": "1044730a1997000b"}] if devices is None \
        else devices

    class Device:
        @staticmethod
        def enumerate(args=""):
            return [d for d in devs if all(kv.split("=")[1] == d.get(kv.split("=")[0]) for kv in
                                           filter(None, str(args).split(",")))]

        def __init__(self, args):
            if busy:
                raise RuntimeError("Unable to create context: resource busy")
            self.rate, self.freq, self.pos, self.gainmode, self.gain = 0.0, 0.0, 0, None, None
            m.calls.append(("open", args))

        def getSampleRateRange(self, d, c):
            return [_Range(521e3, 61.44e6)]

        def getFrequencyRange(self, d, c):
            return [_Range(325e6, 3.8e9)]

        def getGainRange(self, d, c):
            return _Range(0.0, 73.0)

        def setSampleRate(self, d, c, r):
            m.calls.append(("rate", d, r))
            self.rate = r

        def getSampleRate(self, d, c):
            return self.rate

        def setFrequency(self, d, c, f):
            m.calls.append(("freq", d, f))
            self.freq = f

        def getFrequency(self, d, c):
            return self.freq

        def hasFrequencyCorrection(self, d, c):
            return False

        def hasGainMode(self, d, c):
            return True

        def setGainMode(self, d, c, on):
            m.calls.append(("agc", d, on))

        def setGain(self, d, c, g):
            m.calls.append(("gain", d, g))

        def listAntennas(self, d, c):
            return ["A_BALANCED"]

        def setAntenna(self, d, c, a):
            m.calls.append(("antenna", d, a))

        def getHardwareKey(self):
            return "PlutoSDR"

        def getHardwareInfo(self):
            return {"serial": "1044730a1997000b"}

        def setupStream(self, d, fmt, ch):
            m.calls.append(("setupStream", d, fmt, tuple(ch)))
            return object()

        def activateStream(self, st):
            m.calls.append(("activate",))

        def deactivateStream(self, st):
            m.calls.append(("deactivate",))

        def closeStream(self, st):
            m.calls.append(("closeStream",))

        def readStream(self, st, buffs, n, flags=0, timeoutUs=100000):
            if overflow_at is not None and self.pos >= overflow_at and not getattr(self, "_ov", False):
                self._ov = True
                self.pos += 200_000                           # samples the driver dropped
                return _Result(m.SOAPY_SDR_OVERFLOW)
            if self.pos >= len(iq):
                return _Result(m.SOAPY_SDR_TIMEOUT)
            k = min(n, len(iq) - self.pos)
            buffs[0][:k] = iq[self.pos:self.pos + k]
            self.pos += k
            return _Result(k)

    m.Device = Device
    return m


CH, RATE, OFF = 433_475_000.0, 1_000_000.0, 50_000.0


def _cfg():
    c = CFG.Config()
    c.receiver.source, c.receiver.channel_hz, c.receiver.sample_rate = "pluto", CH, RATE
    c.receiver.soapy_args, c.receiver.lo_offset_hz = "", OFF
    c.filters.allowed_sources = ["4Z5ABC"]
    return c


def _run(mod, monkeypatch, tmp_path, cfg=None):
    monkeypatch.setitem(sys.modules, "SoapySDR", mod)
    cfg = cfg or _cfg()
    src = make_source(cfg)
    src.label = "SYNTHETIC"
    run = ReceiverRun(cfg, src, None, log_root=tmp_path)
    run.open()
    for _ in range(200):
        run.step(0.05)
        if src.dev.pos >= len(mod._iq) and not run.step(0.05):
            break
        if src.dev.pos >= len(mod._iq):
            break
    return run, run.close()


def test_pluto_receives_and_never_opens_a_transmit_stream(monkeypatch, tmp_path):
    items = [{"kind": "sms", "text": t} for t in synth.FIELD_MESSAGES[:4]]
    iq = synth.scene(items, RATE, OFF, seed=3)
    mod = fake_soapy(iq)
    mod._iq = iq
    run, summary = _run(mod, monkeypatch, tmp_path)
    assert [m.text for m in run.messages] == synth.FIELD_MESSAGES[:4]
    streams = [c for c in mod.calls if c[0] == "setupStream"]
    assert streams == [("setupStream", RX, "CF32", (0,))]
    assert all(c[1] == RX for c in mod.calls if c[0] in ("rate", "freq", "agc", "gain", "antenna"))
    assert ("open", "driver=plutosdr") in mod.calls                     # pluto source with no args given
    assert ("freq", RX, CH - OFF) in mod.calls and ("agc", RX, True) in mod.calls
    assert mod.calls[-2:] == [("deactivate",), ("closeStream",)]
    st = summary["status"]
    assert st["source"] == "soapy" and st["serial"] == "1044730a1997000b" and st["gaps"] == 0


def test_overflow_is_a_gap_and_the_next_message_still_decodes(monkeypatch, tmp_path):
    items = [{"kind": "sms", "text": "first, cut by the overflow"}, {"kind": "silence", "seconds": 0.5},
             {"kind": "sms", "text": "after the overflow"}]
    iq = synth.scene(items, RATE, OFF, seed=4)
    tx = len(synth.scene(items[:1], RATE, OFF, gap_s=0, noise=0))
    mod = fake_soapy(iq, overflow_at=int(0.4 * RATE) + tx // 3)
    mod._iq = iq
    run, summary = _run(mod, monkeypatch, tmp_path)
    st = summary["status"]
    assert st["overflows"] == 1 and st["gaps"] == 1 and st["stages"]["discontinuities"] == 1
    assert [m.text for m in run.messages] == ["after the overflow"]


def test_soapy_errors_are_named(monkeypatch):
    monkeypatch.setitem(sys.modules, "SoapySDR", fake_soapy(np.zeros(10, np.complex64), devices=[]))
    with pytest.raises(sources.SourceError) as e:
        sources.SoapySource("driver=plutosdr", rate=RATE, centre_hz=CH).open()
    assert e.value.status == sources.NO_DEVICE and "no SoapySDR device" in str(e.value)
    monkeypatch.setitem(sys.modules, "SoapySDR", fake_soapy(np.zeros(10, np.complex64), busy=True))
    with pytest.raises(sources.SourceError) as e:
        sources.SoapySource("driver=plutosdr", rate=RATE, centre_hz=CH).open()
    assert e.value.status == sources.DEVICE_BUSY
    monkeypatch.setitem(sys.modules, "SoapySDR", fake_soapy(np.zeros(10, np.complex64)))
    with pytest.raises(sources.SourceError) as e:
        sources.SoapySource("driver=plutosdr", rate=250_000, centre_hz=CH).open()     # Pluto: >= 521 kS/s
    assert e.value.status == "CONFIG" and "sample rate" in str(e.value)
    with pytest.raises(sources.SourceError) as e:
        sources.SoapySource("driver=plutosdr", rate=RATE, centre_hz=144.8e6).open()    # below 325 MHz
    assert e.value.status == "CONFIG"
    with pytest.raises(sources.SourceError) as e:
        sources.SoapySource("driver=plutosdr", rate=RATE, centre_hz=CH, gain_db=90).open()
    assert e.value.status == "CONFIG" and "gain" in str(e.value)
    with pytest.raises(sources.SourceError) as e:
        sources.SoapySource("driver=plutosdr", rate=RATE, centre_hz=CH, antenna="TX1").open()
    assert e.value.status == "CONFIG"


def test_stream_error_text_without_errtostr(monkeypatch):
    mod = fake_soapy(np.zeros(10, np.complex64))
    del mod.errToStr
    assert sources._soapy_err(mod, -5) == "code -5"
    assert sources._soapy_err(fake_soapy(np.zeros(1, np.complex64)), -4) == "OVERFLOW"


def test_missing_soapysdr_is_reported_not_simulated(monkeypatch):
    monkeypatch.setitem(sys.modules, "SoapySDR", None)          # import fails
    with pytest.raises(sources.SourceError) as e:
        sources.SoapySource("driver=plutosdr", rate=RATE, centre_hz=CH).open()
    assert e.value.status == sources.NO_DEVICE and "not installed" in str(e.value)


def test_decoder_at_pluto_rates():
    for rate in (521_000.0, 1_000_000.0, 2_000_000.0):
        out = []
        d = decoder.Decoder(rate, OFF, label="SYNTHETIC", on_message=out.append)
        d.feed(synth.scene([{"kind": "sms", "text": "בדיקת פלוטו"}], rate, OFF, gap_s=0.2))
        d.flush()
        assert [m.text for m in out] == ["בדיקת פלוטו"], rate


class _NoGetKwargs:
    """Debian 13's SoapySDRKwargs: a mapping (keys, getitem) without ``get``."""

    def __init__(self, d):
        self._d = d

    def keys(self):
        return self._d.keys()

    def __getitem__(self, k):
        return self._d[k]


@pytest.mark.parametrize("hardware_info", [False, True])
def test_enumeration_result_without_get_does_not_break_open(monkeypatch, hardware_info):
    from m17link_sdr import sources
    mod = fake_soapy(np.zeros(16, np.complex64))
    monkeypatch.setitem(sys.modules, "SoapySDR", mod)
    monkeypatch.setattr(mod.Device, "enumerate",
                        staticmethod(lambda *a, **k: [_NoGetKwargs({"driver": "sdrplay", "serial": "S123"})]))
    if hardware_info:
        monkeypatch.setattr(mod.Device, "getHardwareInfo", lambda self: _NoGetKwargs({"origin": "x"}))
    else:
        monkeypatch.delattr(mod.Device, "getHardwareInfo")
    src = sources.SoapySource("driver=sdrplay", rate=1_000_000, centre_hz=433_425_000)
    src.open()
    try:
        assert src.serial == "S123"
    finally:
        src.close()
