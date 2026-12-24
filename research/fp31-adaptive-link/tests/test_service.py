# SPDX-License-Identifier: MIT
"""Blind data, the services B and D, and the quality framework. SIMULATION."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "bench")]

from alink import blind as B, phy, policy as X, quality as Q, service as V  # noqa: E402
from alink.convo import Conversation  # noqa: E402

R = V.Rules()


# ---------------------------------------------------------------- blind words
def test_words_differ():
    """No word looks like another, at any shift of the two."""
    w = {k: B.word(k) for k in B.WORDS}
    for a in w:
        for b in w:
            c = np.abs(np.correlate(w[a], w[b], "full")) / 9 / 192
            if a == b:
                c[191] = 0
            assert c.max() < .40, (a, b, c.max())


def test_airtime_of_a_text_and_an_answer():
    assert B.airtime("text0", 4) == pytest.approx(2.08, abs=.03) and B.airtime("pos0", 4) == pytest.approx(.8, abs=.03) and B.airtime("ack", 4) == pytest.approx(.32, abs=.03)


# ---------------------------------------------------------------- D: the state machine
def test_silence_is_unknown_not_failed():
    s = V.Station(R)
    s.said()
    assert s.state == V.OK
    s.said()
    assert s.state == V.UNKNOWN and s.state in V.OFFERS                      # a text is offered as a check
    s.hears(1.)
    assert s.state == V.OK
    quiet = V.Station(V.Rules(unanswered=0))
    for _ in range(9):
        quiet.said()
    assert quiet.state == V.OK


def test_failure_needs_two_reports_and_an_answer_to_return():
    s = V.Station(R)
    s.verdict(False, 0.)
    assert s.state == V.DOUBT
    s.verdict(True, 1.)
    s.verdict(False, 2.)
    s.verdict(False, 3.)
    assert s.state == V.FAILED
    s.answer(.4, 4.)                                                        # data works, voice would not
    assert s.state == V.FAILED
    s.answer(.02, 5.)
    assert s.state == V.OK


def test_no_answer_is_shown_apart():
    s = V.Station(R)
    for t in (0., 1.):
        s.verdict(False, t)
    s.no_answer(2.)
    assert s.state == V.FAILED
    s.no_answer(3.)
    assert s.state == V.SILENT
    s.hears(4.)                                                             # the peer lives; my direction is still unproven
    assert s.state == V.FAILED
    s.answer(.0, 5.)
    assert s.state == V.OK


# ---------------------------------------------------------------- D in conversations
def test_strong_link_never_offers():
    for seed in range(4):
        r = V.run(Conversation("strong static", seed), R)
        assert not any(x["data"] for x in r) and all(x["usable"] for x in r)


def test_one_direction_dead_is_found_by_the_peers_report():
    rows = V.run(Conversation("one direction dead", 1), R)
    dead = [x for x in rows if x["way"] == 1]                               # B's voice never arrives; A's does and says so
    assert [x["data"] for x in dead[:2]] == [False, False] and all(x["data"] for x in dead[3:])
    assert not any(x["data"] for x in rows if x["way"] == 0)                # A hears nothing, keeps talking, and is understood
    assert any(x["check"] and x["text"] and not x["text_ok"] for x in rows if x["way"] == 0)       # its texts arrive; A cannot know
    old = V.run(Conversation("one direction dead", 1), V.Rules(keep_voice=False))
    assert V.score(old)["false"] > 10                                       # silence taken for failure would take good voice away


def test_own_reception_misleads_when_asymmetric():
    c = Conversation("one direction dead", 2)
    own, rep = (V.score(V.run(c, V.Rules(evidence=e))) for e in ("own", "report"))
    assert own["not_offered"] >= rep["not_offered"]


def test_total_loss_shows_nothing_confirmed_and_recovers():
    rows = V.run(Conversation("complete loss and recovery", 3), R)
    during = [x for x in rows if 260 < x["t"] < 305]
    assert during and all(x["state"] == V.SILENT and not x["text"] for x in during)
    assert not any(x["data"] for x in rows if x["t"] > 420)


def test_position_needs_consent_and_a_fix():
    c = Conversation("one direction dead", 4)
    assert {x["position"] for x in V.run(c, R, consent=(True, False)) if x["data"] and x["way"] == 1} == {"no consent"}
    seen = [x for s in range(6) for x in V.run(Conversation("very weak static", s), V.Rules(evidence="none"))]
    assert {"no valid fix"} < {x["position"] for x in seen}
    assert all(x["age"] >= 0 for x in seen if "age" in x and not np.isnan(x["age"])) and all("age" not in x for x in seen if x["position"] in ("no valid fix", "no consent"))


def test_truth_is_the_same_for_every_rule():
    c = Conversation("shadowing 6 dB", 5)
    a, b = (V.run(c, r) for r in (R, V.Rules(evidence="truth")))
    assert [x["usable"] for x in a] == [x["usable"] for x in b] and V.score(b)["false"] == V.score(b)["not_offered"] == 0
    assert V.run(c, R) == V.run(c, R) or str(V.run(c, R)) == str(V.run(c, R))


# ---------------------------------------------------------------- quality curves
def test_curves_say_what_they_are():
    q = Q.all_curves()
    assert len(q) >= 5 and not any(c.kind == "measured_human" for c in q)    # nobody has listened yet
    for c in q:
        assert c.table().shape == (3, 26) and (np.diff(c.table(), axis=1) <= 1e-9).all()
    with pytest.raises(ValueError):
        Q.Curve("x", "measured", "?", {m: [[0, 1]] for m in Q.MODES})


def analysis(n):
    return {"listeners": n, "conditions": {k: {"words": {"mean": v}} for k, v in {"original none/0": .95, "imbe_4400 none/0": .8, "imbe_4400 isolated/0.1": .7, "mbe_2400 none/0": .6, "mbe_2400 isolated/0.1": .5, "mbe_2400 isolated/0.2": .3,
                                                                                 "codec2_1600 none/0": .3, "codec2_3200 none/0": .6}.items()}}


def test_word_test_becomes_a_curve():
    c = Q.from_wordtest(analysis(20))
    assert c.kind == "measured_human" and c.q("LR", np.array([0, .1, .2, .5])).tolist() == [.6, .5, .3, 0.] and any("codec2_1600" in a for a in c.assumed)
    assert Q.from_wordtest(json.loads(json.dumps(analysis(1)))).kind == "pilot"


def test_no_policy_beats_the_bound():
    c, q = Conversation("asymmetric 6 dB", 6), Q.all_curves()
    for k in q:
        t = k.table()
        top = (Q.seconds(c, Q.best(c, t)) * t).sum()
        for m in (lambda st: X.Fixed("HD"), lambda st: X.Fixed("LR"), lambda st: Q.Manual(st), lambda st: Q.Assisted(X.Params(), st), lambda st: X.Directional(X.Params())):
            assert (Q.seconds(c, c.run(m)) * t).sum() <= top + 1e-6


def test_people_at_the_switch():
    c = Conversation("weak static", 7)
    sent = c.run(lambda st: Q.Manual(st))
    assert sent[0][1] == "HD" and "LR" in {m for _, m in sent}               # gives up HD, tries it again now and then
    assert {m for _, m in c.run(lambda st: Q.Assisted(X.Params(), st))} == {"LR"}


@pytest.mark.skipif(not phy.available(), reason="libprobe.so needs the prepared firmware tree")
def test_two_level_data_opens_no_voice_call():
    """Two-level signals pass the CRC-6 of Codec2 1600 frames now and then; a tight limit on repaired bits keeps them out (results/recognition_hard.csv)."""
    import recognition_hard as RH
    n = np.sum([RH.job((RH.ALIEN[5], None, 50000 + s))[2][:, 0] for s in range(12)], 0)
    assert n[list(RH.RULES).index("2 agree + place + strict")] == 0
