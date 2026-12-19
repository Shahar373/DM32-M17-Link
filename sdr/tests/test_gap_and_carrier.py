# SPDX-License-Identifier: MIT
"""Regression tests for IR-S4-8 (second call lost after a digital-zero gap) and the long non-M17 carrier finding.
SYNTHETIC/HOST. Every check on LBT keeps its safety direction: the detector must never read IDLE while a signal is on the
air (``false_idle_s == 0``); what the fixes remove is the receiver resetting itself in the middle of a burst, and a long
carrier leaving the channel falsely BUSY for ever."""
import numpy as np
import pytest

from m17link_sdr import activity, gap_study, noise_floor_study as nfs, rxfilter
from m17link_sdr.modem_rx import ModemReceiver


@pytest.mark.parametrize("gap", [0.02, 0.1, 0.3, 0.6, 1.0, 2.0])
def test_zero_gap_between_two_calls_keeps_both_calls_whole(gap):
    r = gap_study.run("zero", gap, 250_000.0, gate=True)
    assert r["streams"] == 2 and r["frames_ok"] == [25, 25] and r["wrong_frames"] == 0
    assert r["false_idle_s"] == 0.0 and r["floor_resets"] == 0


@pytest.mark.parametrize("kind,gap", [("disc", 0.3), ("restart", 0.3), ("halfduplex", 0.4)])
def test_discontinuity_restart_and_halfduplex_transition_keep_the_second_call(kind, gap):
    r = gap_study.run(kind, gap, 250_000.0, gate=True)
    assert r["streams"] == 2 and r["frames_ok"] == [25, 25] and r["wrong_frames"] == 0 and r["false_idle_s"] == 0.0


@pytest.mark.parametrize("cnr", [25.0, 60.0, 70.0])
def test_noisy_gap_with_a_very_strong_signal_does_not_reset_the_receiver_mid_burst(cnr):
    r = gap_study.run("noise", 0.3, 250_000.0, gate=True, cnr_db=cnr)
    assert r["frames_ok"] == [25, 25] and r["wrong_frames"] == 0 and r["false_idle_s"] == 0.0


def test_zero_gap_at_the_production_rate_1_msps():
    r = gap_study.run("zero", 0.3, 1_000_000.0, gate=True)
    assert r["frames_ok"] == [25, 25] and r["floor_resets"] == 0 and r["false_idle_s"] == 0.0


def test_the_study_reproduces_the_original_failure_with_the_gate_off():
    """Guards the guard: with the fix disabled the study must show the loss, otherwise it proves nothing."""
    off = gap_study.run("disc", 0.3, 250_000.0, gate=False)
    assert off["frames_ok"][1] < 25 and off["floor_resets"] > 0


def test_a_real_gain_step_is_still_a_level_step():
    """The signal-vs-step gate must not blind the level-step relearn: +10 dB of common-mode gain on noise is reset."""
    rate, off = nfs.RATE, nfs.OFFSET
    z = rxfilter.filtered_noise(int(3 * rate), rate, 200e3, lo_offset_hz=off, sigma=0.01, seed=3)
    z[int(1.5 * rate):] *= np.float32(10 ** (10 / 20))
    rx = ModemReceiver(rate, off, label="SYNTHETIC")
    for i in range(0, len(z), 32768):
        rx.feed(z[i:i + 32768])
    assert rx.m["floor_resets"] >= 1


# ---- long non-M17 carrier -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("dur", [0.5, 1.5, 3.0, 5.0])
def test_long_carrier_never_reads_idle_while_present_and_the_channel_clears_after_it(dur):
    rate, off = 1_000_000.0, 50_000.0
    z = rxfilter.filtered_noise(int(8.0 * rate), rate, 200e3, lo_offset_hz=off, sigma=0.01, seed=4)
    t = np.arange(len(z)) / rate
    m = (t >= 0.5) & (t < 0.5 + dur)
    z[m] += (0.02 * np.exp(2j * np.pi * (off + 1500) * t[m])).astype(np.complex64)
    rx = ModemReceiver(rate, off, label="SYNTHETIC")
    sig = {"t": 0.0}
    det = activity.ActivityDetector(rate, clock=lambda: sig["t"]).attach(rx)
    tl = []
    rx.segment_listeners.append(lambda e, en, mm: (sig.__setitem__("t", e / rate), tl.append((e / rate, det.busy()))))
    for i in range(0, len(z), 32768):
        rx.feed(z[i:i + 32768])
    ts = np.array([a for a, _ in tl])
    busy = np.array([b for _, b in tl])
    end = 0.5 + dur
    during = (ts > 0.8) & (ts < end)
    assert busy[during].all(), "IDLE reported while a carrier was on the air (unsafe)"
    after = ts > end + 1.0
    assert busy[after].mean() < 0.02, f"{busy[after].mean():.2%} BUSY more than 1 s after the carrier ended"
