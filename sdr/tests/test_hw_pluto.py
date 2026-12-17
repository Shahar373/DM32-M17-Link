# SPDX-License-Identifier: MIT
"""PlutoRadio against the fake pyadi-iio device: configuration, accounting, recovery, TX refusal, inspection and a
SYNTHETIC loopback. HOST only; no hardware, nothing transmitted."""
import gc
import os
import subprocess
import sys
import textwrap

import numpy as np
import pytest

from m17link_sdr.hw import fakeiio as F
from m17link_sdr.hw import pluto as P

FAST = dict(sample_rate=1_000_000, buffer_s=0.005)      # 5000-sample buffers


def radio(faults=None, signal=None, allow_tx=False, cfg=None, **kw):
    dev = F.FakeDevice(faults=faults, signal=signal)
    r = P.PlutoRadio(cfg or P.PlutoConfig(**FAST), adi_module=F.fake_adi_module(dev), allow_tx=allow_tx,
                     sleep=lambda s: None, **kw)
    return dev, r


def test_config_no_correction_default_and_profile():
    c = P.PlutoConfig()
    assert c.rx_freq_correction_hz == 0 and c.tx_freq_correction_hz == 0       # never a borrowed +3600
    assert c.rx_lo_hz == c.frequency_hz - c.lo_offset_hz
    c2 = P.PlutoConfig.from_profile({"serial": "X", "rx_correction_hz": -1234.4, "tx_correction_hz": 3600})
    assert c2.rx_lo_hz == c2.frequency_hz - 100_000 - 1234 and c2.tx_lo_hz == c2.frequency_hz + 3600
    assert P.PlutoConfig.from_profile(None).tx_freq_correction_hz == 0


def test_validate():
    assert P.validate(P.PlutoConfig()) == []
    bad = P.validate(P.PlutoConfig(frequency_hz=7_000_000_000, sample_rate=100_000, tx_attenuation_db=-30.1,
                                   lo_offset_hz=5_000, rx_freq_correction_hz=60_000))
    joined = " ".join(bad)
    for word in ("rx_lo_hz", "sample_rate", "0.25 dB", "DC spike", "rx_freq_correction_hz"):
        assert word in joined
    assert any("cuts the channel" in x for x in P.validate(P.PlutoConfig(rf_bandwidth_hz=200_000)))


def test_capabilities_reported_and_assumed():
    dev, r = radio()
    r.open()
    c = r.caps
    assert c["lo_hz"]["source"] == "reported" and c["lo_hz"]["value"] == [70e6, 6e9]
    assert c["temperature_c"]["value"] == 38.5
    assert c["overflow_reporting"]["value"] is False
    class Bare:  # a device that reports nothing
        pass
    b = P.capabilities(Bare())
    assert b["lo_hz"]["source"] == "assumed" and b["temperature_c"]["source"] == "unsupported"


def test_open_configures_rx_and_leaves_tx_idle():
    dev, r = radio()
    r.open()
    a = dev.attrs
    assert a["rx_lo"] == r.cfg.rx_lo_hz and a["tx_lo"] == r.cfg.tx_lo_hz and a["sample_rate"] == 1_000_000
    assert a["tx_hardwaregain_chan0"] == -89.75 and dev.tx_lo_powerdown and a["tx_cyclic_buffer"] is False
    names = [n for n, _ in dev.set_log]
    assert names.index("tx_hardwaregain_chan0") < names.index("tx_lo")       # idle before the TX LO is touched
    assert r.identity()["serial"] == dev.serial and r.identity()["fake"]
    assert dev.tx_log == []


def test_read_normalised():
    dev, r = radio(signal=F.ArraySignal(np.full(10_000, 0.5 + 0.25j)))
    r.open()
    z = r.read()
    assert z.dtype == np.complex64 and len(z) == 5000
    assert np.allclose(z, 0.5 + 0.25j, atol=1e-3)
    assert r.last_gap is None and r.stats["reads"] == 1


def test_open_close_idempotent_200_cycles_no_leak():
    dev, r = radio()
    for _ in range(200):
        r.open()
        r.open()
        r.read()
        r.close()
        r.close()
    gc.collect()
    assert dev.live_handles == 0 and dev.rx_buffers_live == 0 and dev.tx_buffers_live == 0
    assert dev.opens == 200 and dev.tx_log == []


def test_unavailable_and_invalid_config():
    dev, r = radio(faults=F.Faults(unavailable=True))
    with pytest.raises(P.HwUnavailable):
        r.open()
    dev, r = radio(faults=F.Faults(invalid_config=("rx_lo",)))
    with pytest.raises(P.HwError):
        r.open()
    assert not r.is_open and dev.live_handles == 0
    dev, r = radio(cfg=P.PlutoConfig(frequency_hz=7_000_000_000, **FAST))
    with pytest.raises(P.HwError, match="outside"):
        r.open()
    assert dev.tx_log == []


def test_calibration_serial_mismatch_refused():
    cfg = P.PlutoConfig.from_profile({"serial": "SOMEONE-ELSE", "rx_correction_hz": 10}, **FAST)
    dev, r = radio(cfg=cfg)
    with pytest.raises(P.HwError, match="serial"):
        r.open()


def test_timeout_empty_short_nonfinite_accounting():
    dev, r = radio(faults=F.Faults(timeout_after_reads=1, empty_reads=(3,), partial_reads=(4,), nonfinite_at=(5,)))
    r.open()
    gaps = []
    for _ in range(5):
        z = r.read()
        gaps.append(r.last_gap)
        assert np.isfinite(z.view(np.float32)).all()
    assert gaps == [None, "timeout", "empty_buffer", "short_read", None]
    s = r.stats
    assert s["timeouts"] == 1 and s["empty_reads"] == 1 and s["short_reads"] == 1 and s["nonfinite_samples"] == 1
    assert s["gaps"] == 3


def test_buffer_alloc_failure_recovers():
    dev, r = radio(faults=F.Faults(buffer_alloc_fail=True))
    r.open()
    assert len(r.read()) == 0 and r.last_gap == "buffer_alloc_failed"
    dev.faults.buffer_alloc_fail = False
    assert len(r.read()) == 5000


def test_disconnect_reconnect_with_backoff():
    sleeps = []
    dev = F.FakeDevice(faults=F.Faults(disconnect_after_reads=3, reconnect_fail_times=2))
    r = P.PlutoRadio(P.PlutoConfig(**FAST), adi_module=F.fake_adi_module(dev), sleep=sleeps.append,
                     backoff_s=0.5, backoff_max_s=8)
    r.open()
    for _ in range(3):
        r.read()
    z = r.read()                                   # the disconnect, then 2 failed opens and one good one
    assert len(z) == 0 and r.last_gap == "reconnect"
    assert sleeps == [0.5, 1.0, 2.0]
    assert r.stats["reconnects"] == 1 and r.stats["reconnect_failures"] == 2
    assert len(r.read()) == 5000
    assert dev.attrs["rx_lo"] == r.cfg.rx_lo_hz and dev.attrs["tx_hardwaregain_chan0"] == -89.75
    assert dev.tx_log == []


def test_reconnect_gives_up_bounded():
    dev, r = radio(faults=F.Faults(disconnect_after_reads=0, reconnect_fail_times=100), max_reconnects=4)
    r.open()
    with pytest.raises(P.HwError, match="4 reconnect attempts"):
        r.read()
    assert r.stats["reconnect_failures"] == 4 and not r.is_open and dev.tx_log == []


def test_unexpected_reset_detected_and_reapplied():
    dev, r = radio(faults=F.Faults(unexpected_reset_after_reads=2), verify_every=1)
    r.open()
    r.read(), r.read()
    assert r.last_gap is None
    r.read()                                      # the device reverted to power-on defaults during this read
    assert r.last_gap == "device_reset" and r.stats["config_resets"] == 1
    assert dev.attrs["rx_lo"] == r.cfg.rx_lo_hz and dev.attrs["tx_hardwaregain_chan0"] == -89.75
    assert dev.tx_lo_powerdown


def test_transmit_refusals():
    dev, r = radio()
    r.open()
    with pytest.raises(P.TxInhibited, match="allow_tx"):
        r.transmit(np.zeros(100, np.complex64))
    with pytest.raises(P.TxInhibited):
        r.arm()
    dev, r = radio(allow_tx=True)
    r.open()
    with pytest.raises(P.TxInhibited, match="not armed"):
        r.transmit(np.zeros(100, np.complex64))
    r.arm()
    for bad in (np.zeros(0, np.complex64), np.ones(10, np.float32), np.full(10, 1.2 + 0j, np.complex64),
                np.full(10, np.nan + 0j, np.complex64)):
        with pytest.raises(P.TxInhibited):
            r.transmit(bad)
    assert dev.tx_log == [] and r.stats["tx_refused"] == 5
    r.close()
    assert not r.armed                             # closing disarms


def test_transmit_when_armed_is_single_noncyclic_burst():
    dev, r = radio(allow_tx=True)
    r.open()
    r.arm()
    dev.attrs["tx_cyclic_buffer"] = True           # even if something set it, transmit forces it off
    out = r.transmit(np.full(1000, 0.5 + 0j, np.complex64))
    assert len(dev.tx_log) == 1
    e = dev.tx_log[0]
    assert e["cyclic"] is False and e["samples"] == 1000 and e["attenuation_db"] == -30.0
    assert e["lo_powerdown"] is False and e["peak"] == pytest.approx(0.5 * P.TX_SCALE)
    assert out["airtime_s"] == pytest.approx(0.001)
    r.tx_idle()
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75 and dev.tx_lo_powerdown and dev.tx_buffers_live == 0


def test_transmit_error_idles():
    dev, r = radio(allow_tx=True, faults=F.Faults(tx_error=True))
    r.open()
    r.arm()
    with pytest.raises(OSError):
        r.transmit(np.full(100, 0.1 + 0j, np.complex64))
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75 and dev.tx_lo_powerdown


def test_inspect_report_fake_is_read_only():
    rep = P.inspect_report(None, fake=True)
    assert rep["ok"] and rep["label"] == "FAKE_DEVICE" and rep["transmitted"] is False
    assert rep["identity"]["serial"] and "settings_now" in rep and "rx" not in rep
    dev = F.FakeDevice()
    rep = P.inspect_report("usb:", fake=True, adi_module=F.fake_adi_module(dev))
    assert dev.set_log == [] and dev.tx_log == []          # nothing written without rx_seconds
    rep = P.inspect_report("usb:", fake=True, adi_module=F.fake_adi_module(dev), rx_seconds=0.2)
    assert rep["ok"] and rep["rx"]["samples"] >= 200_000 and dev.tx_log == []
    assert dev.attrs["tx_hardwaregain_chan0"] == -89.75 and dev.live_handles == 0


def test_inspect_report_without_pyadi():
    rep = P.inspect_report("usb:", fake=False, adi_module=None) if "adi" not in sys.modules else None
    if rep is None:
        pytest.skip("an adi module is importable here")
    assert rep["ok"] is False and "pyadi-iio" in rep["error"]
    assert "contexts" in rep["discover"]


def test_discover_never_raises():
    assert P.discover(lambda: {"usb:1.2.5": "0456:b673 (Analog Devices Inc. PlutoSDR (ADALM-PLUTO))"})[
        "contexts"][0]["pluto"] is True
    assert P.discover(lambda: {})["diagnostic"]

    def boom():
        raise RuntimeError("usb stack")
    assert "usb stack" in P.discover(boom)["diagnostic"]


def test_synthetic_hebrew_loopback_through_radio():
    from m17link_sdr import channel, testsig
    from m17link_sdr.modem_rx import ModemReceiver
    text = "שלום מהטלגרם — בדיקת לולאה 123"
    tr = testsig.build([text], rate=1_000_000.0, offset_hz=100_000.0, seed=4)
    z = channel.apply(tr.z, tr.rate, channel.Impairments(cnr_db=25), seed=5, signal_power=tr.signal_power)
    sig = F.ArraySignal(z, after=lambda n, d: np.zeros(n))
    dev = F.FakeDevice(signal=sig)
    r = P.PlutoRadio(P.PlutoConfig(sample_rate=1_000_000, buffer_s=0.05), adi_module=F.fake_adi_module(dev))
    got = []
    rx = ModemReceiver(1_000_000.0, 100_000.0, label="SYNTHETIC", on_message=got.append)
    r.open()
    while not sig.done:
        b = r.read()
        if r.last_gap:
            rx.discontinuity(r.last_gap)
        rx.feed(b)
    rx.feed(r.read())
    rx.close()
    r.close()
    assert [m.text for m in got] == [text]
    assert got[0].label == "SYNTHETIC" and dev.tx_log == []


# the gateway's package directory: M17LINK_GATEWAY_VGW, else this checkout's gateway/vgw when it has one
GW = os.environ.get("M17LINK_GATEWAY_VGW") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "gateway", "vgw")


@pytest.mark.skipif(not os.path.isdir(GW), reason="gateway package not available (set M17LINK_GATEWAY_VGW)")
def test_gateway_plutodevice_against_fake():
    """Compatibility evidence: the gateway's own PlutoDevice (feature/gateway, unmodified) opens, reads and idles
    against this fake through sys.modules['adi']. Runs in a subprocess so the gateway's path set-up stays isolated."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = textwrap.dedent(f"""
        import sys
        sys.path[:0] = [{GW!r}, {here!r}]
        from m17link_sdr.hw import fakeiio as F
        dev = F.FakeDevice()
        F.install_fake_adi(dev)
        from m17link_vgw.config import Config
        from m17link_vgw.radio.pluto import PlutoDevice
        cfg = Config()
        cfg.radio.pluto.uri = "usb:"
        d = PlutoDevice(cfg)
        d.open()
        z = d.read()
        assert len(z) == int(cfg.radio.pluto.sample_rate * 0.05), len(z)
        assert dev.attrs["tx_hardwaregain_chan0"] == -89.75 and dev.tx_lo_powerdown
        assert d.info["serial"] == dev.serial
        d.close()
        assert dev.tx_log == []
        print("GATEWAY_OK")
    """)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    if "No module named" in p.stderr and "pydantic" in p.stderr:
        pytest.skip("gateway dependencies not installed")
    assert "GATEWAY_OK" in p.stdout, p.stderr[-2000:]
