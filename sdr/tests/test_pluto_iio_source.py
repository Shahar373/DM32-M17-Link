# SPDX-License-Identifier: MIT
"""PlutoIioSource (pyadi-iio, receive-only) and the FIR-aware capability detection. HOST with the fake IIO device;
the real-device evidence (operator-reported) is in sdr/docs/HARDWARE_VALIDATION_MATRIX.md."""
import numpy as np
import pytest

from m17link_sdr import config as C
from m17link_sdr import sources
from m17link_sdr.hw import fakeiio as F
from m17link_sdr.hw import pluto


def fake(**kw):
    dev = F.FakeDevice(**kw)
    return dev, F.fake_adi_module(dev)


def real_like():
    """A Pluto that lists 2083333 S/s as its minimum yet accepts 1 MS/s (what the Rev.C / fw v0.32 did)."""
    dev, adi = fake(fir_low_rates=True)
    dev.reported_min_rate = 2_083_333
    return dev, adi


def test_capabilities_account_for_the_fir_path():
    dev, adi = real_like()
    caps = pluto.capabilities(adi.Pluto("ip:x"))
    sr = caps["sample_rate"]
    assert sr["reported_min"] == 2_083_333 and sr["source"] == "reported+fir(api)"
    assert sr["value"][0] == pluto.API_MIN_RATE == 521_000          # what adi.ad936x.sample_rate accepts, NOT 65105
    assert sr["hardware_theoretical_min"] == 65_105 and sr["verified_rates"] == [1_000_000]
    assert pluto.rate_status(1_000_000, caps) == "verified"
    assert pluto.rate_status(2_000_000, caps) == "api_supported_unverified"
    assert pluto.rate_status(300_000, caps) == "unsupported" and pluto.rate_status(65_105, caps) == "unsupported"
    assert caps["fir_low_rates"]["value"] is True
    cfg = pluto.PlutoConfig(uri="ip:x", sample_rate=1_000_000, frequency_hz=431_850_000, lo_offset_hz=50_000,
                            rf_bandwidth_hz=200_000)
    assert pluto.validate(cfg, caps) == []                       # 1 MS/s is no longer reported as unsupported
    bad = pluto.PlutoConfig(uri="ip:x", sample_rate=300_000, frequency_hz=431_850_000, lo_offset_hz=50_000,
                            rf_bandwidth_hz=200_000)
    assert any("sample_rate" in p for p in pluto.validate(bad, caps))   # below the Python API minimum is refused (65105 is never advertised)


def test_capabilities_when_the_device_lists_low_rates_still_respect_the_api_minimum():
    _, adi = fake(fir_low_rates=True)
    caps = pluto.capabilities(adi.Pluto())
    assert "reported_min" not in caps["sample_rate"]
    assert caps["sample_rate"]["value"][0] == pluto.API_MIN_RATE        # the Python setter raises below 521e3


def test_the_source_reports_the_rate_status():
    dev, adi = real_like()
    r = pluto.PlutoRadio(pluto.PlutoConfig(uri="ip:x", sample_rate=1_000_000, lo_offset_hz=50_000, rf_bandwidth_hz=200_000),
                         adi_module=adi, rx_only=True)
    r.open()
    assert r.identity()["sample_rate_status"] == "verified"
    r.close()
    r2 = pluto.PlutoRadio(pluto.PlutoConfig(uri="ip:x", sample_rate=2_000_000, lo_offset_hz=50_000, rf_bandwidth_hz=200_000),
                          adi_module=adi, rx_only=True)
    r2.open()
    assert r2.identity()["sample_rate_status"] == "api_supported_unverified"
    r2.close()


def test_pyadi_iio_api_minimum_is_documented_from_its_source():
    # pyadi-iio 0.0.17 and 0.0.21: adi/ad936x.py `if rate < 521e3: raise ValueError(...)`
    assert pluto.API_MIN_RATE == 521_000 and pluto.HARDWARE_MIN_RATE == 65_105 and pluto.VERIFIED_RATES == (1_000_000,)


def test_receive_only_radio_writes_no_tx_attribute():
    dev, adi = real_like()
    r = pluto.PlutoRadio(pluto.PlutoConfig(uri="ip:x", sample_rate=1_000_000, lo_offset_hz=50_000,
                                           rf_bandwidth_hz=200_000), adi_module=adi, rx_only=True)
    r.open()
    z = r.read()
    r.close()
    assert len(z) > 0
    assert not [k for k, _ in dev.set_log if k.startswith("tx_")]
    assert dev.tx_log == []
    with pytest.raises(pluto.TxInhibited):
        r.arm()
    with pytest.raises(ValueError):
        pluto.PlutoRadio(pluto.PlutoConfig(), adi_module=adi, rx_only=True, allow_tx=True)


def test_source_reads_blocks_and_reports_identity():
    dev, adi = real_like()
    s = sources.PlutoIioSource("ip:192.168.2.1", rate=1_000_000, channel_hz=431_850_000, lo_offset_hz=50_000,
                               gain_mode="slow_attack", bandwidth_hz=200_000, buffer_samples=32768, adi_module=adi)
    s.open()
    try:
        assert s.rate == 1_000_000 and s.centre_hz == 431_800_000
        assert s.caps["receive_only"] and s.caps["rate_readback"] == 1_000_000
        assert any("FIR" in n for n in s.notes)
        got = 0
        for _ in range(4):
            b = s.read()
            if b is not None:
                assert b.z.dtype == np.complex64 and np.all(np.abs(b.z) <= 1.5)
                got += len(b.z)
        assert got >= 32768
        assert s.stats["blocks"] >= 1
    finally:
        s.close()
    assert not [k for k, _ in dev.set_log if k.startswith("tx_")]


def test_source_errors_map_to_source_errors():
    def boom(uri):
        raise OSError("no device")
    import types
    adi = types.SimpleNamespace(Pluto=boom)
    s = sources.PlutoIioSource("ip:1.2.3.4", rate=1_000_000, channel_hz=431_850_000, adi_module=adi)
    with pytest.raises(sources.SourceError) as e:
        s.open()
    assert e.value.status == sources.NO_DEVICE


def test_make_source_and_config_validation():
    from m17link_sdr.runner import make_source
    cfg = C.Config()
    cfg.receiver.source = "pluto_iio"
    cfg.receiver.channel_hz = 431_850_000
    cfg.receiver.sample_rate = 1_000_000
    cfg.receiver.pluto_uri = "ip:192.168.2.1"
    cfg.receiver.pluto_buffer_samples = 32768
    assert not [e for e in C.validate(cfg, for_live=True) if "receiver" in e]
    src = make_source(cfg)
    assert isinstance(src, sources.PlutoIioSource) and src.want_rate == 1_000_000 and src.buffer_samples == 32768
    cfg.receiver.pluto_gain_mode = "bogus"
    assert any("pluto_gain_mode" in e for e in C.validate(cfg, for_live=True))
    cfg.receiver.source = "pluto"            # SoapySDR stays as it was
    assert type(make_source(cfg)).__name__ == "SoapySource"
