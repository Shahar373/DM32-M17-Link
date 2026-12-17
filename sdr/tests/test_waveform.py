# SPDX-License-Identifier: MIT
"""Offline TX waveform analysis (SYNTHETIC; not a compliance measurement)."""
import numpy as np
import pytest

from m17link_sdr import synth, waveform as W

TEXT = "שלום מהטלגרם"
RATE = 1_000_000.0


@pytest.fixture(scope="module")
def report():
    sy = W.sms_symbols(TEXT)
    z = synth.to_iq(synth.baseband("sms", TEXT, "4Z5ABC"), RATE, 0.0) * np.float32(0.5)
    pad = np.zeros(50_000, np.complex64)
    nfr = -(-(len(synth.sms_payload(TEXT)) + 2) // 25)
    return W.analyze_iq(np.concatenate([pad, z, pad]), RATE, 0.0, sy, n_frames=nfr)


def test_levels_after_matched_filter_match_m17_nominal(report):
    lv = report["symbol_levels"]["after_rx_rrc"]
    assert lv["outer_inner_ratio"] == pytest.approx(3.0, abs=0.03)
    assert lv["outer_hz"] == pytest.approx(2400, abs=40)
    assert lv["inner_hz"] == pytest.approx(800, abs=15)
    assert lv["eye_opening_fraction"] > 0.9


def test_tx_only_levels_show_rrc_isi(report):
    # a lone RRC pulse is not Nyquist: the transmitted deviation at symbol centres has ISI (eye partly closed)
    lv = report["symbol_levels"]["tx_only"]
    assert lv["eye_opening_fraction"] < 0.6
    assert report["deviation"]["peak_hz"] < 4000


def test_spectrum_and_envelope(report):
    s = report["spectrum"]
    assert 6_000 < s["obw99_hz"] < 14_000
    assert s["in_channel_fraction"] > 0.99
    assert s["acpr_upper_dbc"] < -25 and s["acpr_lower_dbc"] < -25
    assert s["oob_beyond_12k5_dbc"] < -50
    assert report["envelope"]["std_over_mean"] < 1e-3
    assert report["clipping"]["fraction"] == 0
    assert report["discontinuities"]["phase_jumps"] == 0
    assert report["label"] == "SYNTHETIC" and "NOT a regulatory" in report["note"]


def test_edges_and_duration(report):
    e = report["edges"]
    assert e["leading_silence_s"] == pytest.approx(0.05, abs=1e-4)
    assert e["hard_on_step"] and e["hard_off_step"]      # the core switches the carrier on without a ramp
    assert report["duration"]["consistent"]


def test_clipping_and_discontinuity_detected():
    z = synth.to_iq(synth.baseband("sms", "HELLO", "4Z5ABC"), 250_000.0, 0.0)
    z2 = (np.clip(z.real * 2, -1, 1) + 1j * np.clip(z.imag * 2, -1, 1)).astype(np.complex64)
    z2[5000] *= -1
    r = W.analyze_iq(z2, 250_000.0)
    assert r["clipping"]["fraction"] > 0.1
    assert r["discontinuities"]["phase_jumps"] >= 1


def test_fixture_round_trip_and_golden(tmp_path):
    f = W.make_fixture(tmp_path / "fx", TEXT, rate=250_000.0, offset_hz=25_000.0)
    z, meta = W.read_fixture(f["meta"])
    g = meta["global"]
    assert g["m17link:synthetic"] is True and g["m17link:text"] == TEXT and "authorized" in g["m17link:tx_safe_note"]
    f2 = W.make_fixture(tmp_path / "fx2", TEXT, rate=250_000.0, offset_hz=25_000.0)
    z2, _ = W.read_fixture(f2["data"])
    c = W.compare_golden(z, z2)
    assert c["correlation"] > 0.999999 and c["max_abs_diff"] < 1e-5 and c["length_diff"] == 0
    # the fixture decodes back to the exact text
    from m17link_sdr.replay import replay_decode
    out = replay_decode(f["meta"], "modem")
    assert [m["text"] for m in out["messages"]] == [TEXT] and out["label"] == "SYNTHETIC"


def test_plot(tmp_path):
    pytest.importorskip("matplotlib")
    z = synth.to_iq(synth.baseband("sms", "HI", "4Z5ABC"), 250_000.0, 0.0)
    assert W.plot(z, 250_000.0, tmp_path / "w.png", symbols=W.sms_symbols("HI"))
    assert (tmp_path / "w.png").stat().st_size > 1000
