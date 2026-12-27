# SPDX-License-Identifier: MIT
"""Levels, noise scaling and textbook references: the errors these catch are 3 dB, sample-rate and filter-gain mistakes."""
import numpy as np
import pytest
from scipy import signal
from lrd import detect as D, radio as R, units as U


def rng(s=1):
    return np.random.default_rng(s)


@pytest.mark.parametrize("fs", [8000, 48000, 192000])
def test_noise_density_does_not_depend_on_the_sample_rate(fs):
    z = R.Channel(30.).apply(np.zeros(0), rng(), 0, 8., fs)
    f, p = signal.welch(z, fs, nperseg=1024, return_onesided=False, detrend=False)
    assert abs(U.db(p.mean()) + 30.) < .05                       # N0 = -30 dB per Hz re a unit carrier
    assert abs(U.db(p[np.abs(f) < 2000].mean()) + 30.) < .15
    assert abs(np.var(z.real) / np.var(z.imag) - 1) < .02


def test_conversions():
    assert U.ebn0(40, 100) == pytest.approx(20)
    assert U.esn0(40, .01) == pytest.approx(20)
    assert U.snr(40.969) == pytest.approx(0, abs=1e-3)           # 12.5 kHz
    assert U.shannon_cn0(100) - 20 == pytest.approx(-1.592, abs=.001)
    assert U.shannon_cn0(100, 1e6) == pytest.approx(U.shannon_cn0(100), abs=.001)
    assert U.shannon_cn0(12500, 12500) == pytest.approx(U.db(12500))


@pytest.mark.parametrize("k,eps", [(96, 1e-2), (448, 1e-2), (448, .1)])
def test_finite_block_energy_against_an_exact_achievability_bound(k, eps):
    """2^k orthogonal signals, coherent: P(error) <= E[min(1, 2^k Q(sqrt(2E) + Z))], integrated exactly. The converse must sit just below."""
    from scipy.stats import norm
    z = np.linspace(-9, 9, 20001)
    err = lambda e: np.trapezoid(norm.pdf(z) * np.exp(np.minimum(0, k * np.log(2) + norm.logsf(np.sqrt(2 * e) + z))), z)      # noqa: E731
    lo, hi = 1., 1e4
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if err(m) > eps else (lo, m)
    assert 0 < U.db(hi) - U.finite_block_energy(k, eps) < .25
    assert U.finite_block_energy(10 ** 6, 1e-3) - 60 == pytest.approx(-1.59, abs=.05)


def test_coherent_binary():
    """Matched filter on oversampled antipodal pulses gives the exact BPSK error rate."""
    r, os, n, eb = rng(), 8, 200000, 5.
    b = r.integers(0, 2, n)
    fs, rs = 48000., 6000.
    z = np.repeat(1. - 2 * b, os).astype(complex)
    z = z + (r.normal(size=z.size) + 1j * r.normal(size=z.size)) * U.noise_sd(eb + U.db(rs), fs)
    e = np.mean((z.reshape(-1, os).sum(1).real < 0) != b)
    assert e == pytest.approx(U.ber_bpsk(eb), rel=.07)


@pytest.mark.parametrize("M,es", [(2, 8.), (4, 8.), (16, 8.)])
@pytest.mark.parametrize("cfo", [0., 412.7])
def test_noncoherent_orthogonal_fsk(M, es, cfo):
    """The whole IQ chain - continuous-phase tones at 48 kHz, noise, decimation, energies - against the exact formula."""
    r, n, T = rng(M), 4000, .03
    k = r.integers(0, M, n)
    tones = (np.arange(M) - (M - 1) / 2) / T
    z = R.Channel(es - U.db(T), cfo=cfo).apply(R.ideal_tx(tones[k], T), r, .1, .1)
    e = D.energies(R.front(z, "iq"), .1, cfo, tones, T, n)
    p, want = np.mean(e.argmax(1) != k), U.ser_mfsk_nc(es, M)
    assert abs(p - want) < 4 * np.sqrt(want * (1 - want) / n) + .003
    n0, s = D.noise_and_signal(e)
    assert U.db(s / n0) == pytest.approx(es, abs=.25)            # the blind level estimate


def test_exact_symbol_error_formula():
    s = U.lin(6.)
    assert U.ser_mfsk_nc(6., 2) == pytest.approx(.5 * np.exp(-s / 2), rel=1e-3)


def test_information_measure():
    r = rng()
    assert D.bicm_info(4, 25., r) > .999
    assert D.bicm_info(4, -25., r) < .02
    b = r.integers(0, 2, 40000)
    x = (1 - 2. * b) + r.normal(0, 1, b.size)                    # BPSK at Es/N0 = -3.01 dB: capacity 0.486
    assert D.gmi(2 * x, b) == pytest.approx(.486, abs=.01)
    assert D.gmi(7 * x, b) == pytest.approx(D.gmi(2 * x, b), abs=1e-3)       # scale does not matter


def test_fading_has_unit_power_and_the_right_doppler():
    g = np.concatenate([R.fading(20000, 1000, 5., rng(s)) for s in range(40)])
    assert np.mean(np.abs(g) ** 2) == pytest.approx(1, abs=.06)
    a = np.mean([np.real(np.vdot(x[:-31], x[31:])) / x.size for x in np.split(g, 40)])      # J0(2 pi 5 .031) = 0.777
    assert a == pytest.approx(.777, abs=.08)


def test_intervals():
    assert U.upper95(0, 1000) == pytest.approx(.00299, abs=2e-5)
    lo, hi = U.wilson(90, 100)
    assert lo == pytest.approx(.826, abs=.002) and hi == pytest.approx(.945, abs=.002)
    assert U.threshold([1, 2, 3], [0, .5, 1], .75) == pytest.approx(2.5)
    assert np.isnan(U.threshold([1, 2], [0, .5], .9))
