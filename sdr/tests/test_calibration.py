# SPDX-License-Identifier: MIT
"""Calibration profiles and offline estimators (SYNTHETIC IQ; nothing touches a device)."""
import json

import numpy as np
import pytest

from m17link_sdr import calibration as K, channel, replay, testsig


def test_tone_offset_accuracy():
    rate, n, f0 = 250_000.0, 250_000, 1234.5
    rng = np.random.default_rng(1)
    t = np.arange(n) / rate
    s = np.exp(2j * np.pi * (f0 + 437.25) * t)
    sigma = np.sqrt(10 ** (-20 / 10) / 2)                    # 20 dB per-sample SNR
    z = s + sigma * (rng.normal(size=n) + 1j * rng.normal(size=n))
    r = K.estimate_tone_offset(z, rate, f0)
    assert abs(r["error_hz"] - 437.25) < 5
    assert 0 < r["uncertainty_hz"] < 5
    assert r["snr_db"] == pytest.approx(20, abs=1.5)


def test_m17_offset_from_recording(tmp_path):
    # one historical lab observation used as a test value only: +3600 Hz on one Pluto (not a default)
    tr = testsig.build([testsig.CORPUS["he_short"], testsig.CORPUS["mixed"]], rate=250_000.0, offset_hz=50_000.0)
    z = channel.apply(tr.z, tr.rate, channel.Impairments(cnr_db=20, cfo_hz=3600.0), seed=3,
                      signal_power=tr.signal_power)
    meta = replay.write_sigmf(tmp_path / "rec", z, tr.rate, 433_475_000.0, label="SYNTHETIC", offset_hz=50_000.0)
    rep = K.analyze_recording(meta)
    est = rep["estimate"]
    assert est["n"] >= 2 and est["messages"] == 2
    assert abs(est["error_hz"] - 3600.0) <= 100
    assert rep["label"] == "SYNTHETIC"
    assert rep["ppm"] == pytest.approx(est["error_hz"] / 433_475_000.0 * 1e6)


def test_profile_store_and_ppm(tmp_path):
    p = K.CalibrationProfile("ADALM-PLUTO", "1044739a470b000a090018007ecf7f5ea8", uri="usb:1.2.5",
                             reference_frequency_hz=433_475_000.0, rx_error_hz=-1300.0, rx_uncertainty_hz=20.0,
                             method="cw-tone-fft", n_measurements=5, label="SYNTHETIC")
    assert p.rx_correction_hz == -1300.0       # RX: correction = +error (added to the LO)
    assert p.ppm(p.rx_error_hz) == pytest.approx(-2.999, abs=1e-3)
    st = K.CalibrationStore(tmp_path / "cal")
    path = st.save(p)
    d = json.loads(path.read_text())
    assert d["schema"] == K.SCHEMA and d["rx_correction_hz"] == -1300.0 and d["tx_error_ppm"] is None
    q = st.load(p.serial)
    assert q.profile_id == p.profile_id and st.list() == [K.safe_serial(p.serial)]
    with pytest.raises(ValueError):
        K.CalibrationProfile("x", "y", label="MAGIC")
    assert K.CalibrationProfile("x", "y").ppm(100.0) is None       # no reference frequency: no ppm


def test_apply_once():
    p = K.CalibrationProfile("ADALM-PLUTO", "S1", reference_frequency_hz=433e6, rx_error_hz=-500.0,
                             tx_error_hz=-480.0, label="SYNTHETIC")
    v = K.apply_profile({}, p)
    assert v["rx_freq_correction_hz"] == -500 and v["tx_freq_correction_hz"] == 480 and v["applied_by"] == p.profile_id
    assert v["afc_prior_hz"] == 0.0
    with pytest.raises(K.DoubleCorrection):
        K.apply_profile(v, p)                                   # the same profile again
    with pytest.raises(K.DoubleCorrection):
        K.apply_profile({"tx_freq_correction_hz": 3600}, p)     # an unknown manual correction is not added to
    w = K.apply_profile({"tx_freq_correction_hz": 3600}, p, replace=True)
    assert w["tx_freq_correction_hz"] == 480 and w["replaced"]


def test_profile_from_report():
    rep = {"label": "FILE_REPLAY", "centre_hz": 433e6,
           "estimate": {"error_hz": 250.0, "uncertainty_hz": 12.0, "n": 9, "method": "m17-sync-residual"}}
    p = K.profile_from_report(rep, device_model="ADALM-PLUTO", serial="S2")
    assert p.rx_error_hz == 250.0 and p.n_measurements == 9 and p.label == "FILE_REPLAY"


def test_correction_signs_cancel_the_error():
    """A model of the LO: the setting plus the oscillator's own error. Applying the profile's corrections must put
    the received signal at its nominal place and the transmitted carrier on the wanted frequency."""
    f, lo_offset, delta = 433_475_000.0, 100_000.0, 2_150.0        # the unit's LO comes out delta Hz high
    rx_set = f - lo_offset
    measured_rx = f - (rx_set + delta)                             # baseband offset seen; nominal is lo_offset
    rx_error = measured_rx - lo_offset                             # received minus true (here -delta)
    tx_error = (f + delta) - f                                     # transmitted minus wanted (+delta)
    p = K.CalibrationProfile("ADALM-PLUTO", "S9", rx_error_hz=rx_error, tx_error_hz=tx_error, label="SYNTHETIC")
    v = K.apply_profile({}, p)
    rx_lo_actual = (f - lo_offset + v["rx_freq_correction_hz"]) + delta
    tx_lo_actual = (f + v["tx_freq_correction_hz"]) + delta
    assert f - rx_lo_actual == pytest.approx(lo_offset, abs=1)
    assert tx_lo_actual == pytest.approx(f, abs=1)
