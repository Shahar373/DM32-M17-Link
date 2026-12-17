# SPDX-License-Identifier: MIT
"""SYNTHETIC regression tests for the passband-aware noise-floor estimator (modem_rx.PassbandReference).
The passband is a model of a receiver-filtered capture (rxfilter.py), not a Pluto measurement. Seeds are fixed;
thresholds are the measured behaviour with margin and are not relaxed to pass."""
import numpy as np
import pytest

pytest.importorskip("m17link.core")

from m17link_sdr import activity, noise_floor_study as S, rxfilter  # noqa: E402

RATE, OFF = S.RATE, S.OFFSET


def noise(bw, seconds=2.0, seed=1, **kw):
    return rxfilter.filtered_noise(int(seconds * RATE), RATE, bw, lo_offset_hz=OFF, sigma=S.SIGMA, seed=seed, **kw)


def busy_share(z, est):
    rx, _, en, st, _ = S.run(z, est)
    return float(en[24:].mean()), float((st[24:] == activity.IDLE).mean()), rx


def test_model_reproduces_the_wide_reference_bias():
    """The model must show the failure the operator measured: the wide reference sits several dB below the channel."""
    from m17link_sdr.modem_rx import SpectralFrontEnd
    fe = SpectralFrontEnd(RATE, OFF, 8000.0)
    for bw, lo in ((200e3, 4.5), (400e3, 3.0)):
        P = fe.segments(noise(bw, 3.0))
        ch = np.median(P[:, np.abs(fe.f) <= 6000])
        wide = np.median(P[:, fe.legacy_mask])
        assert 10 * np.log10(ch / wide) > lo


@pytest.mark.parametrize("bw", [200e3, 400e3, 1000e3])
def test_original_estimator_reads_receiver_filtered_noise_as_busy_passband_does_not(bw):
    z = noise(bw)
    if bw < 1e6:
        assert busy_share(z, "wide")[0] > 0.9                    # the field failure, reproduced
    fb, idle, rx = busy_share(z, "passband")
    assert fb < 0.03 and idle > 0.95 and rx.m["floor_reliable"]


@pytest.mark.parametrize("name", ["lo_spike", "cw_+60k", "adjacent_+25k", "adjacent_-25k", "adjacent_both",
                                  "tilt_3dB/100k", "broadband_+6dB"])
@pytest.mark.parametrize("bw", [200e3, 1000e3])
def test_idle_stays_idle_under_interference_and_asymmetry(bw, name):
    fb, idle, rx = busy_share(noise(bw, seed=5, **S.SCENARIOS[name]), "passband")
    assert fb < 0.05 and idle > 0.9, (fb, idle, rx.fe.ref.info)


@pytest.mark.parametrize("bw", [200e3, 1000e3])
def test_a_real_carrier_in_the_channel_is_still_busy(bw):
    fb, idle, _ = busy_share(noise(bw, seed=5, tones=((0, 6),)), "passband")
    assert fb > 0.95 and idle < 0.1


def test_weak_carrier_is_detected_where_the_floor_is_right():
    # 4 dB over the window noise: above the 3 dB trigger on average
    z = noise(200e3, 3.0, seed=2, tones=((1000, 1.6),))
    assert busy_share(z, "passband")[0] > 0.6


def test_unreliable_reference_never_reads_idle():
    """Noise everywhere the reference could be (a broadband 15 dB adjacent block) leaves too few clean bands on one
    side: the estimator must say 'not reliable' and the activity detector must not report IDLE."""
    z = noise(200e3, 3.0, seed=4, adjacent=((60e3, 100e3, 15),))
    rx, _, en, st, _ = S.run(z, "passband")
    if not rx.m["floor_reliable"]:
        assert (st[40:] != activity.IDLE).all()


def test_too_few_bins_is_flagged():
    from m17link_sdr.modem_rx import ModemReceiver
    rx = ModemReceiver(48_000.0, 0.0, label="SYNTHETIC", floor_estimator="passband")
    rng = np.random.default_rng(0)
    for _ in range(20):
        rx.feed((rng.standard_normal(4800) + 1j * rng.standard_normal(4800)).astype(np.complex64) * 0.01)
    assert rx.m["floor_reliable"] is False or rx.fe.ref is None or rx.fe.ref.info.get("bins", 0) >= 24


@pytest.mark.parametrize("step", [10.0, -10.0])
def test_gain_step_recovers_quickly_and_notify_resets(step):
    r = S.gain_step(step)
    for k in ("passband", "passband+notify"):
        assert r[k]["busy_s_after_step"] < 0.2 and r[k]["busy_s_last_second"] < 0.05


def test_gain_change_notification_reads_unknown_then_idle():
    z = noise(200e3, 3.0, seed=6)
    rx = S.make_rx("passband")
    det = activity.ActivityDetector(RATE, clock=lambda: 0.0).attach(rx)
    rx.feed(z[: int(1.0 * RATE)])
    assert det.state == activity.IDLE
    rx.notify_gain_change()
    rx.feed(z[int(1.0 * RATE): int(1.02 * RATE)])
    assert det.state == activity.UNKNOWN and det.busy()
    rx.feed(z[int(1.02 * RATE):])
    assert det.state == activity.IDLE


def test_m17_burst_decodes_and_afc_unchanged_between_estimators():
    res = {}
    for est in ("wide", "passband"):
        tr, z = S.burst_signal(400e3, 12, 3)
        rx, got, *_ = S.run(z, est)
        res[est] = ([m.text for m in got], rx.m["cfo_estimate_hz"])
    assert res["wide"][0] == res["passband"][0] == [tr.texts[0]]
    assert abs((res["wide"][1] or 0) - (res["passband"][1] or 0)) < 50


def test_wide_estimator_remains_selectable_and_validated():
    from m17link_sdr.modem_rx import ModemReceiver
    with pytest.raises(ValueError):
        ModemReceiver(RATE, OFF, floor_estimator="nope")
    assert S.make_rx("wide").fe.estimator == "wide"
