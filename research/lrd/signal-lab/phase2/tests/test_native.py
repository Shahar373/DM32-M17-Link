# SPDX-License-Identifier: MIT
"""The fixed-point receiver in C, on the samples of the simulated radio: weak, strong, wrong frequency, clock error, noise"""
import shutil

import numpy as np
import pytest

if not (shutil.which("cc") or shutil.which("gcc")):
    pytest.skip("no C compiler", allow_module_level=True)
import build as B
from lrd import exchange as E, modem as X, radio as R

PLANS = {v: E.radio_plans(v) for v in (30, 60)}


def hear(ms, bits, cn0, variant=None, seed=1, hz=700., gain=1.):
    al = [p.mode for p in PLANS[ms].values()]
    m = PLANS[ms][bits].mode
    r = np.random.default_rng([seed, ms, bits])
    u = X.seal(r.integers(0, 2, m.k - 24).astype(np.uint8), 1)
    y = R.Channel(cn0, cfo=hz, drift=.8, ppm=9.).apply(X.send(X.tones_of(m, u, X.tag_of(1, 7)), m), r, 1., .5)
    x = np.clip(np.round(R.dm32(y, phase=.3) * gain), -32768, 32767).astype(np.int16)
    ev = B.Rx(variant or str(ms), al).feed(x)
    return [(e[1].k, bool((e[2] == u).all())) for e in ev if e[0] == "done"]


@pytest.mark.parametrize("ms, bits, cn0", [(30, 448, 23.5), (60, 448, 23.), (30, 96, 23.), (60, 96, 20.), (30, 448, 45.), (60, 448, 45.), (30, 448, 90.), (60, 96, 90.)])
def test_weak_and_strong(ms, bits, cn0):
    assert (bits, True) in hear(ms, bits, cn0)


@pytest.mark.parametrize("variant", [v for v in B.VARIANTS if "K7" not in v])
def test_every_memory_variant_decodes(variant):
    ms = int(variant[:2])
    assert (448, True) in hear(ms, 448, 26., variant, hz=300.)


def test_noise_gives_no_message():
    r = np.random.default_rng(5)
    x = np.clip(np.round(np.convolve(r.normal(0, 9000, 480_000), np.ones(2) / 2, "same")), -32768, 32767).astype(np.int16)
    for v in ("30", "60"):
        ev = B.Rx(v, [p.mode for p in PLANS[int(v)].values()]).feed(x)
        assert not [e for e in ev if e[0] == "done"]


def test_feed_in_any_pieces_gives_the_same():
    m = PLANS[30][96].mode
    r = np.random.default_rng(2)
    u = X.seal(r.integers(0, 2, m.k - 24).astype(np.uint8), 1)
    x = R.dm32(R.Channel(24., cfo=-400.).apply(X.send(X.tones_of(m, u, X.tag_of(1, 7)), m), r, 1., .5), phase=.1)
    al = [p.mode for p in PLANS[30].values()]
    a = B.Rx("30", al).feed(x)
    q, b, i = B.Rx("30", al), [], 0
    while i < x.size:
        k = int(r.integers(1, 700))
        b += q.feed(x[i:i + k])
        i += k
    f = lambda ev: [(e[0], e[1].k) for e in ev]          # noqa: E731
    assert f(a) == f(b) and any(e[0] == "done" for e in a)


@pytest.mark.parametrize("ms", [30, 60])
def test_the_search_may_count_anew_without_shifting_a_burst(ms, monkeypatch):
    """The hop counter would overflow after nine hours. Here it starts again every 2.4 s, also in the middle of a front"""
    monkeypatch.setitem(B.VARIANTS, f"anew{ms}", [f"TONE_N={ms * 8 // 3}", "REBASE=240u"])
    for seed in range(3):
        assert hear(ms, 96, 24., f"anew{ms}", seed) == hear(ms, 96, 24., str(ms), seed) == [(96, True)]
