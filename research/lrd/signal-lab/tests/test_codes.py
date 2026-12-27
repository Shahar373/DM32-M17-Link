# SPDX-License-Identifier: MIT
import json
import numpy as np
import pytest
from lrd import fec as F, modem as X, radio as R, text as T
from lrd.radio import CFG  # noqa: F401
from pathlib import Path

CODES = [lambda k, n: F.Conv(k, n, F.K5), lambda k, n: F.Conv(k, n, F.K7), lambda k, n: F.Conv(k, n, F.K9_3), lambda k, n: F.Conv(k, n, F.K9, tb=False), lambda k, n: F.Polar(k, n), lambda k, n: F.Ldpc(k, n)]


@pytest.mark.parametrize("k,n", [(96, 192), (96, 576), (200, 640)])
@pytest.mark.parametrize("i", range(len(CODES)))
def test_codes_round_trip_and_correct(i, k, n):
    r, c = np.random.default_rng(i), CODES[i](k, n)
    for _ in range(5):
        u = r.integers(0, 2, k - 16).astype(np.uint8)
        u = np.concatenate([u, F.crc(u, 16)])
        x = c.encode(u)
        assert x.size == n
        L = 4 * (1 - 2. * x)
        L[r.permutation(n)[:n // 20]] *= -.5
        v, ok = c.decode(L)
        assert ok and (v == u).all()


def test_viterbi_known_performance():
    """K = 7 rate 1/2, 100 information bits, zero tail, Eb/N0 3 dB (tail not counted): bit errors near the textbook 5e-4."""
    r, bad, N, k = np.random.default_rng(1), 0, 1500, 206
    for _ in range(N):
        u = np.concatenate([r.integers(0, 2, k - 6), np.zeros(6, int)]).astype(np.uint8)
        y = 1 - 2. * F.conv(u, F.K7) + r.normal(0, np.sqrt(1 / 10 ** .3), 2 * k)
        bad += (F.viterbi(y, F.K7) != u).sum()
    assert 2.5e-4 < bad / N / k < 9e-4


def test_fixed_point_viterbi_agrees():
    r = np.random.default_rng(2)
    a = b = 0
    for _ in range(300):
        u = np.concatenate([r.integers(0, 2, 200), np.zeros(8, int)]).astype(np.uint8)
        y = 1 - 2. * F.conv(u, F.K9) + r.normal(0, .82, 416)
        a += (F.viterbi(y, F.K9) != u).any()
        b += (F.viterbi_i8(np.clip(np.round(y * 12), -127, 127).astype(np.int8), F.K9) != u).any()
    assert 5 < a and b <= a * 1.25 + 5


def test_text_is_lossless():
    d = json.loads((Path(F.__file__).resolve().parents[2] / "configs" / "field_messages.json").read_text())
    r = np.random.default_rng(3)
    msgs = [s for k, v in d.items() if k != "note" for s in v]
    msgs += ["".join(chr(int(c)) for c in r.choice(np.r_[32:127, 0x5B0:0x5EB, 0x1F600:0x1F640, 0x400:0x450], n)) for n in (1, 3, 40)] + ["\0", "\U0010ffff", "א\nב\tג"]
    for m in ("0", "1", "2s"):
        for s in msgs:
            e = T.encode(s, T.Model.load(m))
            assert T.decode(e, T.Model.load(m)) == T.decode(e + [0] * 50, T.Model.load(m)) == s


def test_visible_characters():
    assert T.visible("שָׁלוֹם") == 4 and T.visible("👍🏽") == 1 and T.visible("ab ג") == 4 and T.visible("👨‍👩‍👧") == 1


M4 = X.Mode("t", 96, 144)


def test_burst_survives_and_identity_is_checked():
    r = np.random.default_rng(4)
    p = r.integers(0, 2, 72).astype(np.uint8)
    z = R.Channel(27., cfo=-640.).apply(X.send(X.tones_of(M4, X.seal(p, 77), X.tag_of(77, 9)), M4), r, .7, .3)
    y = R.front(z, "remod", r)
    e = X.listen(y, [M4], [5, 77])
    assert e and e[0]["pair"] == 77 and (e[0]["info"] == p).all() and e[0]["tag"] == X.tag_of(77, 9)
    assert abs(e[0]["f0"] + 640) < 9 and abs(e[0]["t0"] - .7) < .005
    assert X.listen(y, [M4], [5, 78])[0]["info"] is None                 # another pair's message is not accepted


def test_soft_values_of_two_messages_are_never_added():
    r, st = np.random.default_rng(5), X.Store()
    a, b = r.integers(0, 2, (2, 72)).astype(np.uint8)
    f = lambda p, msg: R.front(R.Channel(18.).apply(X.send(X.tones_of(M4, X.seal(p, 5), X.tag_of(5, msg)), M4), r, .5, .3), "iq")       # noqa: E731
    for i, (p, msg) in enumerate([(a, 1), (b, 2), (a, 1), (b, 2)] * 2):
        k0 = st.key
        for e in X.listen(f(p, msg), [M4], [5], st, now=8. * i):
            if e["combined"]:
                assert k0 == ("t", e["tag"] // X.VERSIONS)
            if e["info"] is not None:
                assert (e["info"] == p).all()


def test_answer_is_specific():
    r = np.random.default_rng(6)
    t = X.answer_tones(5, 9, 1, 64)
    z = R.Channel(24., cfo=300.).apply(X.send(t, M4), r, .4, .5)
    y = R.front(z, "remod", r)
    ok, s, th = X.hear_answer(y, M4, t, (0., .9))
    assert ok and s > th
    for other in ((5, 8, 1), (5, 9, 0), (6, 9, 1)):
        assert not X.hear_answer(y, M4, X.answer_tones(*other, 64), (0., .9))[0]


def test_versions_send_other_bits_and_add_up():
    m = X.Mode("v", 96, 72)                                               # half of the mother code in each burst
    assert not set(m.places(0)) & set(m.places(1)) and (m.places(2) == m.places(0)).all()
    r, one, two = np.random.default_rng(7), 0, 0
    for i in range(14):
        p, st, done = r.integers(0, 2, 72).astype(np.uint8), X.Store(), False
        for v in (0, 1):
            y = R.front(R.Channel(20.5, cfo=200.).apply(X.send(X.tones_of(m, X.seal(p, 5), X.tag_of(5, i, v)), m), r, .4, .2), "iq")
            e = X.listen(y, [m], [5], st, now=5. * v)
            ok = any(x["info"] is not None and (x["info"] == p).all() for x in e)
            assert ok or all(x["info"] is None for x in e)
            one += ok and v == 0
            done |= ok
        two += done
    assert two >= one + 4


def test_linear_fallback_needs_no_zero_frequency_response():
    import dataclasses
    from lrd import linear as N
    m, rx = N.Mode("lt", 96, 18), dataclasses.replace(R.Dm32(), hp=5.)
    r = np.random.default_rng(8)
    p = r.integers(0, 2, 72).astype(np.uint8)
    x = R.dm32(R.Channel(34., cfo=800.).apply(N.send(m, X.seal(p, 5), X.tag_of(5, 3)), r, .6, .3), rx, .4)
    e = N.listen(x, [m], [5, 6], rx=rx)
    assert e and e[0]["pair"] == 5 and (e[0]["info"] == p).all() and e[0]["tag"] == X.tag_of(5, 3)
    c = N.answer((5, 3, 1), 1536, m)
    x = R.dm32(R.Channel(33., cfo=-500.).apply(N.send_chips(c, m), r, .5, .5), rx, .1)
    assert N.hear_answer(x, m, c, (0., .8), rx)[0] and not N.hear_answer(x, m, N.answer((5, 4, 1), 1536, m), (0., .8), rx)[0]
