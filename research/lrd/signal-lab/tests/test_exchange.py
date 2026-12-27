# SPDX-License-Identifier: MIT
import dataclasses
import numpy as np
import pytest
from lrd import exchange as E, fp31, modem as X, radio as R

TEXT2 = E.plan(448, 2)
SHORT2 = E.plan(96, 2, 30, 32, 64)


@pytest.mark.parametrize("p", [E.plan(448, 1), TEXT2, E.plan(576, 1), E.plan(96, 1, 60, 48, 64), E.plan(96, 2, 60, 40, 48), E.linear_plan(448, 1), E.linear_plan(448, 2), E.linear_plan(96, 1), *E.radio_plans(60).values(), *E.radio_plans(30).values()])
def test_every_plan_ends_inside_the_deadline(p):
    assert p.total_s <= E.DEADLINE_S and (p.linear or p.tries * p.mode.ncoded >= p.mode.k * 1.4)


def test_strong_link_confirms_at_the_first_try():
    x = E.exchange(TEXT2, E.World(28.), 1)
    assert x["tries"] == 1 and x["confirmed_at"] < 15 and not x["false_confirm"] and x["delivered_at"] < x["confirmed_at"]


def test_no_signal_is_never_reported_as_delivered():
    for s in range(6):
        x = E.exchange(SHORT2, E.World(3.), s)
        assert np.isnan(x["delivered_at"]) and np.isnan(x["confirmed_at"]) and not x["wrong"]


def test_a_lost_answer_gives_a_repeat_and_no_second_message():
    x = E.exchange(SHORT2, E.World(26., lose_answers=1), 3)
    assert x["tries"] == 2 and x["duplicates"] == 1 and np.isfinite(x["confirmed_at"])


def test_all_answers_lost_is_delivered_but_not_confirmed():
    x = E.exchange(SHORT2, E.World(26., lose_answers=9), 4)
    assert np.isfinite(x["delivered_at"]) and np.isnan(x["confirmed_at"]) and x["duplicates"] == 1


def test_a_receiver_that_restarts_forgets_and_still_works():
    x = E.exchange(SHORT2, E.World(26., restart_after=1, lose_answers=1), 5)
    assert np.isfinite(x["confirmed_at"]) and not x["wrong"]


def _hear(m, parts, cn0, r, model="iq"):
    n = int(max(at + z.size / R.FS for at, z, _ in parts) * R.FS) + R.FS // 2
    x = np.zeros(n, complex)
    for at, z, f in parts:
        i = int(at * R.FS)
        x[i:i + z.size] += z * np.exp(2j * np.pi * f * np.arange(z.size) / R.FS)
    return R.front(R.Channel(cn0).apply(x, r, 0, 0), model, r)


def test_two_senders_on_top_of_each_other_are_kept_apart():
    m, r = SHORT2.mode, np.random.default_rng(6)
    a, b = (r.integers(0, 2, 72).astype(np.uint8) for _ in "ab")
    z = [X.send(X.tones_of(m, X.seal(p, q), X.tag_of(q, 1)), m) for p, q in ((a, 11), (b, 12))]
    ev = X.listen(_hear(m, [(.5, z[0], 400.), (3.1, z[1], -350.)], 27., r), [m], [11, 12], tries=3)
    got = {e["pair"]: e["info"] for e in ev if e["info"] is not None}
    assert (got[11] == a).all() and (got[12] == b).all()


def test_soft_values_of_different_messages_never_meet():
    m, r, st = SHORT2.mode, np.random.default_rng(8), X.Store()
    for i in range(6):                                                    # too weak alone: only sums could decode
        p = r.integers(0, 2, 72).astype(np.uint8)
        y = R.front(R.Channel(18.).apply(X.send(X.tones_of(m, X.seal(p, 5), X.tag_of(5, i, i % 2)), m), r, .3, .2), "iq")
        assert not any(e["combined"] for e in X.listen(y, [m], [5], st, now=14. * i))
    st.key, st.L, st.at, st.f0 = ("other", 1), np.ones(m.fec.n), 1e9, 0.
    X.listen(y, [m], [5], st, now=90.)
    assert st.key != ("other", 1) or (st.L == 1).all()


def test_an_old_try_is_not_added():
    m, r, st = SHORT2.mode, np.random.default_rng(9), X.Store()
    p = r.integers(0, 2, 72).astype(np.uint8)
    for now in (0., 500.):
        y = R.front(R.Channel(18.6).apply(X.send(X.tones_of(m, X.seal(p, 5), X.tag_of(5, 1, int(now > 0))), m), r, .3, .2), "iq")
        e = X.listen(y, [m], [5], st, now=now)
        assert not any(x["combined"] for x in e)


def test_an_answer_to_another_message_is_not_mine():
    m, r = SHORT2.mode, np.random.default_rng(10)
    y = R.front(R.Channel(30., cfo=300.).apply(X.send(X.answer_tones(7, 3, 1, 64), m), r, .08, .2), "remod", r)
    assert X.hear_answer(y, m, X.answer_tones(7, 3, 1, 64), (0., .16))[0]
    for other in ((7, 4), (8, 3), (7, 2)):
        assert not X.hear_answer(y, m, X.answer_tones(*other, 1, 64), (0., .16))[0]


def test_yardstick_behaves():
    if not (fp31.RES / "fp31_curves.csv").exists():
        pytest.skip("run experiments/e7_fp31_curves.py first")
    r, s = np.random.default_rng(1), np.full(8000, 60.)
    got, ok, air, k = fp31.exchange(s, s, 178, r)
    assert k == 1 and got == pytest.approx(.12 + 11 * .04) and ok == pytest.approx(got + .32)
    x = [fp31.exchange(np.full(8000, 38.), np.full(8000, 38.), 178, r, tries=99) for _ in range(50)]
    assert all(np.isnan(q[1]) for q in x) and max(q[2] for q in x) < 30
    assert np.all(np.diff(fp31.p_right("mcs1", np.arange(35, 55))) >= 0)


@pytest.mark.parametrize("ms", [30, 60])
def test_the_radio_sized_receiver_knows_every_format(ms):
    for i, (k, p) in enumerate(E.radio_plans(ms).items()):
        x = E.exchange(p, E.World(23.5), [ms, i])
        assert np.isfinite(x["confirmed_at"]) and not x["wrong"], k


def test_closing_words_are_unlike_the_repeated_word_and_each_other():
    for reps in (144, 288):
        a, b = X.word(reps), X.last_words(reps)
        assert all((np.roll(a, i) == a).sum() <= 4 for i in range(1, 8)) and not (b == a).any()
        assert min((b[i] != b[j]).sum() for i in range(6) for j in range(i)) >= 4
