# SPDX-License-Identifier: MIT
"""The fake pyadi-iio device itself: limits, faults, TX log. HOST, no hardware."""
import errno
import gc
import sys

import numpy as np
import pytest

from m17link_sdr.hw import fakeiio as F


def mk(**kw):
    dev = F.FakeDevice(**kw)
    return dev, F.fake_adi_module(dev)


def test_defaults_identity_and_attrs():
    dev, adi = mk()
    s = adi.Pluto("usb:")
    assert s.ctx.attrs["hw_serial"] == dev.serial
    assert "AD9364" in s.ctx.attrs["hw_model"]
    assert s.rx_lo == F.DEFAULTS["rx_lo"]
    assert s._ctrl.find_channel("altvoltage1", True).attrs["powerdown"].value == "0"
    assert float(s._ctrl.find_channel("temp0").attrs["input"].value) / 1000 == pytest.approx(38.5)
    assert s._ctrl.find_channel("nonexistent") is None


@pytest.mark.parametrize("name,bad", [("rx_lo", 50_000_000), ("tx_lo", 6_100_000_000), ("sample_rate", 100_000),
                                      ("sample_rate", 70_000_000), ("rx_rf_bandwidth", 100_000),
                                      ("tx_hardwaregain_chan0", 1.0), ("tx_hardwaregain_chan0", -90.0),
                                      ("gain_control_mode_chan0", "auto"), ("rx_buffer_size", 0)])
def test_limits_reject(name, bad):
    _, adi = mk()
    s = adi.Pluto()
    with pytest.raises(ValueError):
        setattr(s, name, bad)


def test_ad9363_narrower_lo_and_fir_rates():
    _, adi = mk(chip="AD9363")
    s = adi.Pluto()
    with pytest.raises(ValueError):
        s.rx_lo = 433_000_000 - 200_000_000     # 233 MHz: fine on AD9364, not on AD9363
    s.rx_lo = 433_000_000
    with pytest.raises(ValueError):
        s.sample_rate = 300_000
    _, adi2 = mk(fir_low_rates=True)
    adi2.Pluto().sample_rate = 300_000


def test_manual_gain_needs_manual_mode_and_atten_steps():
    _, adi = mk()
    s = adi.Pluto()
    with pytest.raises(ValueError):
        s.rx_hardwaregain_chan0 = 30
    s.gain_control_mode_chan0 = "manual"
    s.rx_hardwaregain_chan0 = 30
    s.tx_hardwaregain_chan0 = -30.1
    assert s.tx_hardwaregain_chan0 == -30.0


def test_rx_scaling_and_array_signal():
    z = np.exp(1j * np.linspace(0, 20, 3000)) * 0.5
    dev, adi = mk(signal=F.ArraySignal(z, after=lambda n, d: np.zeros(n)))
    s = adi.Pluto()
    s.rx_buffer_size = 1000
    a = np.concatenate([s.rx() for _ in range(4)])
    assert np.allclose(a[:3000] / 2 ** 11, z, atol=1e-3)
    assert np.all(a[3000:] == 0)
    assert np.max(np.abs(a.real)) <= 2 ** 11


def test_tx_log_and_cyclic_flag():
    dev, adi = mk()
    s = adi.Pluto()
    assert dev.tx_log == []
    s.tx_cyclic_buffer = True
    s.tx(np.ones(10, np.complex64))
    assert dev.tx_log[0]["cyclic"] is True and dev.tx_log[0]["samples"] == 10


def test_fault_unavailable():
    _, adi = mk(faults=F.Faults(unavailable=True))
    with pytest.raises(OSError):
        adi.Pluto("usb:")


def test_fault_disconnect_and_reconnect_failures():
    dev, adi = mk(faults=F.Faults(disconnect_after_reads=2, reconnect_fail_times=2))
    s = adi.Pluto()
    s.rx(), s.rx()
    with pytest.raises(OSError) as e:
        s.rx()
    assert e.value.errno == errno.ENODEV
    with pytest.raises(OSError):
        s.rx_lo                                     # a dead handle stays dead
    for _ in range(2):
        with pytest.raises(OSError):
            adi.Pluto()
    s2 = adi.Pluto()
    assert len(s2.rx()) > 0


def test_fault_timeout_empty_partial_nonfinite():
    dev, adi = mk(faults=F.Faults(timeout_after_reads=1, empty_reads=(3,), partial_reads=(4,), nonfinite_at=(5,)))
    s = adi.Pluto()
    s.rx_buffer_size = 400
    assert len(s.rx()) == 400
    with pytest.raises(TimeoutError):
        s.rx()
    assert len(s.rx()) == 0
    assert len(s.rx()) == 100
    assert np.isnan(s.rx()).any()


def test_fault_invalid_config_alloc_reset_tx_error():
    dev, adi = mk(faults=F.Faults(invalid_config=("rx_lo",), buffer_alloc_fail=True,
                                  unexpected_reset_after_reads=0, tx_error=True))
    s = adi.Pluto()
    with pytest.raises(ValueError):
        s.rx_lo = 433_000_000
    with pytest.raises(OSError) as e:
        s.rx()
    assert e.value.errno == errno.ENOMEM
    s.sample_rate = 1_000_000
    s.rx()                                          # read 1: the device resets itself
    assert s.sample_rate == F.DEFAULTS["sample_rate"] and dev.reset_count == 1
    with pytest.raises(OSError):
        s.tx(np.zeros(4, np.complex64))
    assert dev.tx_log[-1]["error"] == "EIO"


def test_handles_tracked():
    dev, adi = mk()
    hs = [adi.Pluto() for _ in range(5)]
    assert dev.live_handles == 5
    for h in hs:
        h._fake_close()
    del hs
    gc.collect()
    assert dev.live_handles == 0


def test_install_fake_adi_restores():
    prev = sys.modules.get("adi")
    dev = F.FakeDevice()
    undo = F.install_fake_adi(dev)
    import adi  # noqa: F401  - the fake
    assert sys.modules["adi"].FAKE and sys.modules["adi"].device is dev
    undo()
    assert sys.modules.get("adi") is prev
