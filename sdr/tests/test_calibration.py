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


# ---- several measurements, sign check, suggested settings (SYNTHETIC; nothing touches a device) -------------------
def test_aggregate_robust_median_and_outlier():
    ms = [K.Measurement(e, 10.0) for e in (1210.0, 1195.0, 1203.0, 1190.0, 4000.0)]
    r = K.aggregate(ms)
    assert r["n"] == 5 and r["n_used"] == 4 and r["outliers"] == [4000.0]
    assert 1190 <= r["error_hz"] <= 1210 and r["consistent"]
    assert r["spread_hz"] == pytest.approx(20.0)


def test_aggregate_refuses_too_few_or_scattered():
    assert not K.aggregate([K.Measurement(100.0, 5.0), K.Measurement(110.0, 5.0)])["consistent"]
    wide = K.aggregate([K.Measurement(e, 5.0) for e in (0.0, 60.0, 120.0, 180.0)], max_spread_hz=100.0)
    assert not wide["consistent"] and "spread" in wide["reason"]
    assert K.aggregate([])["error_hz"] is None


@pytest.mark.parametrize("direction", ["rx", "tx"])
def test_verify_sign(direction):
    e = 2400.0
    p = K.CalibrationProfile("ADALM-PLUTO", "SN1", **{f"{direction}_error_hz": e})
    c = p.rx_correction_hz if direction == "rx" else p.tx_correction_hz
    after_right = e - c if direction == "rx" else e + c
    after_wrong = e + c if direction == "rx" else e - c
    assert K.verify_sign(e, after_right + 12.0, c)["verdict"] == "SIGN_OK"
    assert K.verify_sign(e, after_wrong, c)["verdict"] == "SIGN_INVERTED"
    assert K.verify_sign(e, 1100.0, c)["verdict"] == "INCONCLUSIVE"
    assert K.verify_sign(e, e, 10.0)["verdict"] == "INCONCLUSIVE"


def test_default_store_dir_env(tmp_path, monkeypatch):
    monkeypatch.setenv(K.ENV_DIR, str(tmp_path / "cal"))
    assert K.default_store_dir() == tmp_path / "cal"
    monkeypatch.delenv(K.ENV_DIR)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert K.default_store_dir() == tmp_path / "xdg" / "m17link" / "calibration"


def test_suggested_settings_are_not_applied():
    p = K.CalibrationProfile("ADALM-PLUTO", "SN9", reference_frequency_hz=433.475e6, rx_error_hz=1500.0)
    s = K.suggested_settings(p)
    assert s["applied"] is False and s["rx_freq_correction_hz"] == 1500 and "tx_freq_correction_hz" not in s
    assert s["rx_error_ppm"] == pytest.approx(1500 / 433.475, abs=1e-3)


def test_cli_aggregate_save_show(tmp_path, capsys):
    from m17link_sdr import labcli
    import argparse
    paths = []
    for i, cfo in enumerate((1500.0, 1520.0, 1480.0)):
        tr = testsig.build([testsig.CORPUS["he_short"]], rate=250_000.0, offset_hz=50_000.0)
        z = channel.apply(tr.z, tr.rate, channel.Impairments(cnr_db=20, cfo_hz=cfo), seed=10 + i,
                          signal_power=tr.signal_power)
        paths.append(str(replay.write_sigmf(tmp_path / f"r{i}", z, tr.rate, 433_475_000.0, label="SYNTHETIC",
                                            offset_hz=50_000.0)))
    ap = argparse.ArgumentParser()
    labcli.register(ap.add_subparsers())
    cal = tmp_path / "cal"
    a = ap.parse_args(["calibration-aggregate", *paths, "--serial", "SN7", "--save", "--dir", str(cal), "--json"])
    assert a.f(a) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["aggregate"]["consistent"] and abs(doc["aggregate"]["error_hz"] - 1500) <= 100
    assert doc["suggested"]["applied"] is False and doc["profile_saved"].startswith(str(cal))
    a = ap.parse_args(["calibration-show", "--serial", "SN7", "--dir", str(cal), "--json"])
    assert a.f(a) == 0
    assert json.loads(capsys.readouterr().out)["profile"]["serial"] == "SN7"
    a = ap.parse_args(["calibration-sign-check", "--before", "1500", "--after", "3010", "--correction", "1500"])
    assert a.f(a) == 1 and "SIGN_INVERTED" in capsys.readouterr().out
