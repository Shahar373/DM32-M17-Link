# SPDX-License-Identifier: MIT
"""Checks of the path model, the unmodified receiver compiled for this computer, the prototype detector and the contract.

  python -m pytest -q research/lrd/hardware/tests        (those of the production code skip without firmware/_work)
"""
import json, os, sys
import numpy as np
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import path_model as pm, detector as D
from exp_threshold import LOW_GAIN

FW = os.path.join(HERE, "..", "..", "..", "firmware", "_work", "pr", "core", "air", "air_softmodem.c")
needs_fw = pytest.mark.skipif(not os.path.exists(FW), reason="the firmware tree is not fetched")


def tone(f, seconds=2.0):
    return np.exp(2j * np.pi * f * np.arange(int(seconds * pm.FS)) / pm.FS)


def test_a_steady_tone_reads_as_its_frequency():
    k = pm.firmware_samples(pm.discriminator(tone(500)), .5)
    assert np.mean(k[4000:-200]) == pytest.approx(500 * pm.COUNTS_PER_HZ * LOW_GAIN * .5, rel=.02)


def test_channel_filter_noise_bandwidth_is_near_twice_its_edge():
    for edge in (1700, 3750):
        assert 2 * edge < pm.enbw(pm.channel_taps(edge)) < 3 * edge


def test_a_high_pass_empties_a_held_tone():
    d = pm.discriminator(tone(300, 3))
    assert abs(np.mean(pm.firmware_samples(d, .5, highpass_hz=1)[-1600:-200])) < .05 * abs(np.mean(pm.firmware_samples(d, .5)[-1600:-200]))


def test_chip_pulse_holds_the_deviation_of_repeated_symbols():
    f = pm.chip_tx(np.array([3, -3, 1, -1]), 300, 96)
    sps = 96 * pm.FS // 4800
    assert np.allclose([f[i * sps + sps // 2] for i in range(4)], [300, -300, 100, -100], atol=3)


def errors(cn0, method, rng, rate=50, dev=300, n=400):
    sps, s = pm.FS // rate, rng.integers(0, 4, n)
    f = np.linspace(-dev, dev, 4)
    x = pm.if_filter(pm.add_noise(np.concatenate([pm.cpfsk(f[s], sps), np.ones(960)]), cn0, rng), 1700)
    k = pm.firmware_samples(pm.discriminator(x), .5)
    spt = pm.FT // rate
    if method == "phase":
        z = pm.rebuilt_iq(k, .5, pm.COUNTS_PER_HZ * LOW_GAIN)[:n * spt].reshape(n, spt)
        d = np.argmax(np.abs(z @ np.exp(-2j * np.pi * np.outer(np.arange(spt), f) / pm.FT)), 1)
    else:
        v = np.mean(k[:n * spt].reshape(n, spt), 1) / (.5 * pm.COUNTS_PER_HZ * LOW_GAIN)
        d = np.argmin(np.abs(v[:, None] - f), 1)
    return np.mean(d != s)


def test_rebuilding_the_phase_beats_averaging_the_discriminator():
    rng = np.random.default_rng(1)
    assert errors(30, "phase", rng) < .02 and errors(30, "average", rng) > .2


def test_detector_finds_its_sync_and_places_it():
    rng, rate, sps = np.random.default_rng(2), 50, 960
    f = np.linspace(-300, 300, 4)[list(D.pattern()[1])] + 410
    x = np.concatenate([np.zeros(12000), pm.cpfsk(f, sps), np.zeros(6000)])
    b = D.run(pm.firmware_samples(pm.discriminator(pm.if_filter(pm.add_noise(x, 32, rng), 1700)), .5), rate, 300)
    i = np.argmax(b[:, 0])
    assert b[i, 0] > 133 and b[i, 3] > 128 and abs(b[i, 1] - 410) < 50 and abs(b[i, 2] - (12000 + 16 * sps) / 6) < 40


@needs_fw
def test_production_modem_refuses_slow_rates():
    import prodmodem as P
    assert [bool(P.fit(r, 2)) for r in (4800, 2400, 1200, 800, 600, 300, 50)] == [True] * 4 + [False] * 3


@needs_fw
def test_production_receiver_opens_a_packet_and_not_noise():
    import prodmodem as P
    from exp_production import receive
    rng = np.random.default_rng(3)
    f = pm.chip_tx(P.LEVEL[P.packet_tx(b"\x05hello" + bytes(8))], 2400)
    assert P.m17(receive(np.concatenate([np.zeros(9600), f, np.zeros(9600)]), 60, rng))["packets"] == 1
    c = P.m17(receive(np.zeros(30 * pm.FS), 0, rng))
    assert c["packets"] == c["calls"] == 0


@needs_fw
def test_limited_soft_values_beat_sliced_bits_and_raw_ones_do_not():
    from exp_production import frames
    t = np.sum([frames((45, 3750, i)) for i in range(4)], 0)        # sent, found, sliced, soft, soft held to +-32
    assert t[4] > t[2] > t[3]


@needs_fw
def test_hd_receiver_opens_on_a_true_header_and_not_on_slow_fsk():
    import exp_hd_false as H
    from exp_production import receive
    rng = np.random.default_rng(1)
    f = np.r_[np.zeros(9600), pm.chip_tx(np.tile(H.header(), 2), 2400), np.zeros(9600)]
    assert H.run(receive(f, 60, rng))["hd_calls"] == 1
    assert H.job((4, 80, 300, 45, 1, 0))["hd_calls"] == 0


def test_contract_has_every_agreed_field():
    c = json.load(open(os.path.join(HERE, "hardware_contract.json")))
    for f in ("baseline_commit hardware_revision rx_sample_domain rx_sample_rate_hz rx_sample_format tx_sample_domain tx_sample_rate_hz tx_deviation_control rx_filtering "
              "tx_filtering dc_response rf_if_bandwidth equivalent_noise_bandwidth frequency_error_constraints clock_constraints available_flash_bytes available_ram_bytes "
              "cpu_budget feasible_modulations uncertain_modulations unsupported_modulations physical_validation_required").split():
        assert f in c, f
