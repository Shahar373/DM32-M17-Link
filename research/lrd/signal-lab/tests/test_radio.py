# SPDX-License-Identifier: MIT
"""The DM32 path as the hardware contract gives it, and what re-modulation does to it."""
import dataclasses
import json
import numpy as np
import pytest
from lrd import detect as D, radio as R, units as U


def tone(f, sec=2.):
    return np.exp(2j * np.pi * f * np.arange(int(sec * R.FS)) / R.FS)


def test_configuration_names_its_contract():
    c = json.loads((R.Path(R.__file__).resolve().parents[2] / "configs" / "dm32.json").read_text())
    assert len(c["contract"]["commit"]) == 40


@pytest.mark.parametrize("f", [-1500., 0., 250.])
def test_scale_and_audio_response(f):
    x = R.dm32(tone(f))
    assert x.dtype == np.int16
    assert np.median(x) == pytest.approx(5.8 * f * 10 ** .04, rel=.006, abs=3)             # +0.8 dB at zero frequency, within the filter's design error
    y = R.linear(x)
    assert np.median(y[200:-200]) == pytest.approx(f, rel=.003, abs=1.)


def test_remodulation_gives_the_signal_back():
    """Without noise the re-modulated signal is the transmitted one, up to a constant phase."""
    r = np.random.default_rng(1)
    s = R.chip_tx(np.repeat(r.choice([-3., -1., 1., 3.], 60), 144), 100.)
    z = R.remod(R.dm32(s))
    want = s[::R.DEC][:z.size]
    c = np.vdot(want[300:-300], z[300:-300]) / (z.size - 600)
    assert abs(c) > .995


def test_remodulation_keeps_the_signal_far_below_the_fm_threshold():
    """25 dB-Hz: the carrier is 14 dB under the noise in the channel filter. Same samples, 30 ms tones: symbol errors of re-modulated samples match
    IQ less about 1 dB; averaging the frequency is close to guessing (3/4 wrong)."""
    r, n, T, c = np.random.default_rng(2), 1500, .03, 25.
    tones = np.array([-100., -100 / 3, 100 / 3, 100.])
    k = r.integers(0, 4, n)
    z = R.Channel(c).apply(R.chip_tx(np.repeat(2. * k - 3, 144), 100.), r, .1, .1)
    x = R.dm32(z)
    e = np.mean(D.energies(R.remod(x), .1, 0., tones, T, n).argmax(1) != k)
    assert U.ser_mfsk_nc(U.esn0(c, T), 4) < e < U.ser_mfsk_nc(U.esn0(c - 1.6, T), 4)
    y = np.add.reduceat(R.linear(x)[800:], np.arange(n) * 240)[:n] / 240
    assert np.mean(np.abs(y[:, None] - tones).argmin(1) != k) > .6


def test_high_pass_destroys_it_and_the_inverse_repairs_it():
    r, n, T, c = np.random.default_rng(3), 700, .03, 27.
    tones = np.array([-100., -100 / 3, 100 / 3, 100.])
    k = r.integers(0, 4, n)
    z = R.Channel(c).apply(R.chip_tx(np.repeat(2. * k - 3, 144), 100.), r, .1, .1)
    rx = dataclasses.replace(R.Dm32(), hp=1.)
    x = R.dm32(z, rx)
    bad = np.mean(D.energies(R.remod(x, rx), .1, 0., tones, T, n).argmax(1) != k)
    good = np.mean(D.energies(R.remod(x, rx, undo_hp=1.), .1, 0., tones, T, n).argmax(1) != k)
    assert bad > .4 and good < .15


def test_dither_follows_the_wanted_frequency():
    f = np.concatenate([np.full(480, 37.), np.full(480, -81.)])
    z = R.chip_tx(R.dither(f, 120.), 120.)
    p = np.unwrap(np.angle(z))
    assert (p[2200] - p[400]) / 2 / np.pi / 1800 * R.FS == pytest.approx(37, abs=.8)
    assert (p[4700] - p[2600]) / 2 / np.pi / 2100 * R.FS == pytest.approx(-81, abs=.8)
    assert R.occupied(z) < 5000


def test_four_tone_burst_needs_only_the_four_levels():
    lv = np.repeat(np.array([-3., 1., 3., -1.]), 144)
    assert set(lv) <= {-3., -1., 1., 3.} and R.occupied(R.chip_tx(np.tile(lv, 20), 100.)) < 400


def test_a_discriminator_that_saturates_ruins_remodulation_and_one_that_does_not_is_harmless():
    """Clicks are full turns: cut at 192 kHz sampling they lose part of the turn. Without a cut in reach the oversampled path equals the plain one."""
    r, T, tones = np.random.default_rng(5), .03, np.array([-100, -100 / 3, 100 / 3, 100.])
    k = r.integers(0, 4, 400)
    z = R.Channel(27.).apply(R.ideal_tx(tones[k], T), r, .1, .1)
    err = [np.mean(D.energies(R.remod(R.dm32(z, dataclasses.replace(R.Dm32(), limit_hz=h))), .1, 0., tones, T, k.size).argmax(1) != k) for h in (0., 1e9, 20e3)]
    assert err[0] < .02 and abs(err[1] - err[0]) < .01 and err[2] > .3


def test_a_wrong_scale_reaches_the_linear_receiver_too():
    x = np.full(400, 580, np.int16)
    a, b = (R.linear(x, dataclasses.replace(R.Dm32(), gain_err=g))[200] for g in (0., .05))
    assert abs(b / a - 1.05) < 1e-9
