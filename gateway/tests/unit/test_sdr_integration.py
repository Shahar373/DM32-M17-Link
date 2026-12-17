# SPDX-License-Identifier: MIT
"""The SDR session's PR #27 integration items G2-G9 on the gateway side.

G2  ModemReceiver (AFC) and ``offset_total_hz``: a station 5 kHz off is decoded and reported 5 kHz off.
G3  VoiceAssembler: voice through the SDR assembler, frame count kept.
G4  ActivityDetector: an analogue FM carrier makes the channel busy (listen before talk), noise does not.
G5  TX edges: raised-cosine ramp from m17link_sdr shape(), in place, same level, same length.
G6  Pluto RF bandwidth >= 2 x (|lo_offset| + 7 kHz), at least 400 kHz.
G7  More than one importable m17link_sdr is detected.

The receiver tests that need the m17link_sdr 0.5 modules skip on an older m17link_sdr (develop's ``sdr/`` before
PR #27); the gateway then runs the legacy Decoder, which the other suites cover. All HOST (synthetic IQ, no RF).
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

from m17link_vgw.radio.modem import M17Demodulator, M17Modulator, ramp_burst, sdr_modem_parts, sdr_tx_shape

RATE, OFFSET = 250_000.0, 50_000.0
modem_path = pytest.mark.skipif(sdr_modem_parts() is None, reason="m17link_sdr without ModemReceiver (pre PR #27)")
has_shape = pytest.mark.skipif(sdr_tx_shape() is None, reason="m17link_sdr without modem_tx.shape (pre PR #27)")


def run(dem, z, noise: float = 0.0, seed: int = 1):
    pad = np.zeros(int(RATE * 0.15), np.complex64)
    zz = np.concatenate([pad, z, pad, pad])
    rng = np.random.default_rng(seed)
    if noise:
        zz = zz + (rng.normal(0, noise, len(zz)) + 1j * rng.normal(0, noise, len(zz)))
    zz = zz.astype(np.complex64)
    n = int(RATE * 0.05)
    for i in range(0, len(zz), n):
        dem.feed(zz[i:i + n])
    dem.flush()


# ---- G2 ------------------------------------------------------------------------------------------------------------
@modem_path
@pytest.mark.parametrize("cfo", [5_000.0, -5_000.0])
def test_g2_station_off_frequency_is_decoded_and_its_offset_reported(cfo):
    got = []
    dem = M17Demodulator(RATE, OFFSET, got.append)
    assert dem.receiver.startswith("ModemReceiver")
    run(dem, M17Modulator(RATE, OFFSET + cfo).text_iq("4X1ABC", "GW1TST", "AFC שלום", 0.3), noise=0.01)
    assert [g.text for g in got if g.kind == "text"] == ["AFC שלום"]
    c = dem.counters()
    # offset_total_hz (not the post-AFC residual) is what the gateway reports
    assert abs(c["carrier_offset_hz"] - cfo) < 400, c
    assert c["afc"]["cfo_total_hz"] is not None
    dem.close()


def test_g2_receiver_named_in_counters():
    dem = M17Demodulator(RATE, OFFSET, lambda f: None)
    c = dem.counters()
    assert c["receiver"] == dem.receiver
    assert ("ModemReceiver" in c["receiver"]) == (sdr_modem_parts() is not None)
    dem.close()


def test_g2_legacy_receiver_can_be_forced():
    dem = M17Demodulator(RATE, OFFSET, lambda f: None, prefer_modem=False)
    assert dem.receiver.startswith("Decoder") and dem.rx is None
    dem.close()


# ---- G3 ------------------------------------------------------------------------------------------------------------
@modem_path
def test_g3_voice_goes_through_the_sdr_assembler():
    got = []
    dem = M17Demodulator(RATE, OFFSET, got.append)
    frames = bytes(range(256)) * 2                                  # 512 codec bytes = 32 M17 frames at 3200
    run(dem, M17Modulator(RATE, OFFSET).voice_iq("4X1ABC", "GW1TST", frames, 3200, 0.3))
    voice = [g for g in got if g.kind == "voice"]
    assert len(voice) == 1
    assert voice[0].voice_frames == frames
    assert dem.voice_stats and dem.counters()["voice"]["last"]
    dem.close()


# ---- G4 ------------------------------------------------------------------------------------------------------------
@modem_path
def test_g4_analogue_fm_carrier_makes_the_channel_busy_noise_does_not():
    dem = M17Demodulator(RATE, OFFSET, lambda f: None)
    rng = np.random.default_rng(3)
    n = int(RATE * 0.05)
    for _ in range(20):                                             # 1 s of noise
        dem.feed(((rng.normal(0, 0.01, n) + 1j * rng.normal(0, 0.01, n))).astype(np.complex64))
    cs = dem.channel_state()
    assert cs.busy is False and cs.state == "IDLE", cs
    t = np.arange(int(RATE * 1.0)) / RATE                            # 1 s of a 1 kHz tone, 3 kHz deviation, FM
    ph = 2 * np.pi * OFFSET * t + 3.0 * np.sin(2 * np.pi * 1_000 * t)
    z = (0.3 * np.exp(1j * ph) + (rng.normal(0, 0.01, len(t)) + 1j * rng.normal(0, 0.01, len(t)))).astype(np.complex64)
    for i in range(0, len(z), n):
        dem.feed(z[i:i + n])
    cs = dem.channel_state()
    assert cs.busy is True and cs.state in ("ENERGY_DETECTED", "OTHER_ACTIVITY"), cs
    dem.close()


# ---- G5 ------------------------------------------------------------------------------------------------------------
@has_shape
def test_g5_ramp_in_place_equals_sdr_shape_and_keeps_the_level():
    shape = sdr_tx_shape()
    rate = 1_000_000.0
    z = M17Modulator(rate, 100_000).text_iq("4X1ABC", "GW1TST", "ramp", 1.0)
    pad = int(rate * 0.05)
    out = np.zeros(len(z) + 2 * pad, np.complex64)
    out[pad:pad + len(z)] = z
    assert ramp_burst(out, pad, len(z), rate) == "shape"
    nr = int(round(2e-3 * rate))
    ref = shape(z, rate, ramp_ms=2.0, pad_s=0.05, backoff_db=0.0)          # pad, lead, z, tail, pad
    assert len(ref) == len(out) + 2 * nr
    np.testing.assert_allclose(out, ref[nr:-nr], atol=1e-6)
    assert np.allclose(out[pad:pad + len(z)], z)                           # the frame itself is untouched
    assert abs(np.abs(out).max() - 1.0) < 1e-3                              # level unchanged (unit before scaling)
    assert out[pad - nr - 1] == 0 and abs(out[pad - nr]) < 1e-3            # grows out of silence
    assert out[pad + len(z) + nr] == 0


def test_g5_without_shape_the_edges_stay_as_before(monkeypatch):
    import m17link_vgw.radio.modem as modem
    monkeypatch.setattr(modem, "sdr_tx_shape", lambda: None)
    out = np.zeros(1000, np.complex64)
    out[100:900] = 1
    before = out.copy()
    assert modem.ramp_burst(out, 100, 800, 250_000.0) == "step"
    assert np.array_equal(out, before)


@has_shape
def test_g5_pluto_burst_is_ramped_and_scaled_as_before():
    from vgw_fakes import fake_adi_module  # noqa: F401  (Pluto import path needs no device here)
    from m17link_vgw.radio.pluto import TX_SCALE
    rate = 1_000_000.0
    z = M17Modulator(rate, 100_000).text_iq("4X1ABC", "GW1TST", "x", 1.0)
    pad = int(rate * 0.05)
    out = np.zeros(len(z) + 2 * pad, np.complex64)
    out[pad:pad + len(z)] = z
    ramp_burst(out, pad, len(z), rate)
    out *= np.float32(TX_SCALE)
    assert abs(np.abs(out).max() - TX_SCALE) < TX_SCALE * 1e-3             # 8192: RF level unchanged by G5


# ---- G6 ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("lo,bw", [(100_000, 400_000), (0, 400_000), (-100_000, 400_000), (250_000, 520_000),
                                   (193_000, 400_000), (194_000, 410_000)])
def test_g6_rf_bandwidth_keeps_the_channel_inside_the_filter(lo, bw):
    from m17link_vgw.radio.pluto import rf_bandwidth_hz
    assert rf_bandwidth_hz(lo) == bw
    assert rf_bandwidth_hz(lo) >= 2 * (abs(lo) + 7_000)


def test_g6_pluto_open_sets_the_bandwidth(make_cfg, monkeypatch):
    from vgw_fakes import fake_adi_module
    from m17link_vgw.radio import pluto
    adi = fake_adi_module()
    monkeypatch.setitem(sys.modules, "adi", adi)
    cfg = make_cfg(radio={"backend": "pluto", "pluto": {"lo_offset_hz": 100_000}})
    dev = pluto.PlutoDevice(cfg, rx=True)
    dev.open()
    assert dev.sdr.rx_rf_bandwidth == 400_000 and dev.sdr.tx_rf_bandwidth == 400_000


# ---- G7 ------------------------------------------------------------------------------------------------------------
def test_g7_two_copies_of_m17link_sdr_are_found(tmp_path):
    from m17link_vgw import _paths
    for d in ("vendor", "site"):
        (tmp_path / d / "m17link_sdr").mkdir(parents=True)
        (tmp_path / d / "m17link_sdr" / "__init__.py").write_text("")
    (tmp_path / "empty").mkdir()
    found = _paths.copies("m17link_sdr", [str(tmp_path / "vendor"), str(tmp_path / "empty"), str(tmp_path / "site"),
                                          str(tmp_path / "vendor")])
    assert found == [os.path.realpath(tmp_path / "vendor"), os.path.realpath(tmp_path / "site")]


def test_g7_this_checkout_has_one_copy():
    from m17link_vgw import _paths
    assert len(_paths.copies("m17link_sdr")) == 1
