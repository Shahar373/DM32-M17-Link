# SPDX-License-Identifier: MIT
import csv
import dataclasses

import numpy as np
import pytest

from alink import HERE, convo as V, data as D, linkmodel as L, phy, policy as X
from alink.recog import first
from alink.traces import scenarios


def rows(n):
    with open(HERE / "results" / n) as f:
        return list(csv.DictReader(f))


def heard(at, loss=0., holes=False, mode="LR"):
    return X.Heard(mode, not holes, True, {"LR16": 0., "LR": loss / 4, "HD": loss}, 0, at)


def test_scenarios_cover_the_brief_and_repeat_exactly():
    S = scenarios()
    assert len(S) == 25
    for n, f in S.items():
        a, b = f(np.random.default_rng(3)), f(np.random.default_rng(3))
        assert (a.ab == b.ab).all() and (a.ba == b.ba).all() and np.isfinite(a.ab).all() and a.ab.size == 120000


def test_every_algorithm_meets_the_same_luck():
    c, d = V.Conversation("shadowing 6 dB", 5), V.Conversation("shadowing 6 dB", 5)
    a = V.score(c, c.run(lambda s: X.Fixed("LR")))
    c.run(lambda s: X.Directional(X.Params()))
    assert V.score(c, c.run(lambda s: X.Fixed("LR"))) == a or all(np.array_equal(x, y, equal_nan=True) for x, y in zip(V.score(d, d.run(lambda s: X.Fixed("LR"))).values(), a.values()))


def test_model_is_monotone_and_close_to_the_modem():
    c = np.linspace(35, 60, 200)
    for m in L.MODES:
        assert (np.diff(L.p_right(m, c)) >= -1e-9).all()
        f = L.MODES[m].family
        assert np.abs(L.equivalent(L.ber(c[50:120], f), f) - c[50:120]).max() < .15
    e = [float(r["model_right"]) - float(r["modem_right"]) for r in rows("model_check.csv") if float(r["doppler_hz"]) <= 10]
    assert np.abs(e).max() < .09 and np.sqrt(np.mean(np.square(e))) < .04


def test_committed_table_is_what_the_code_gives():
    n = "asymmetric 6 dB"
    got = []
    for s in range(3):
        c = V.Conversation(n, s)
        got.append(V.score(c, c.run(lambda st: X.Directional(X.Params())))["usable"])
    r = next(r for r in rows("system.csv") if r["scenario"] == n and r["algorithm"] == "B directional")
    assert abs(np.mean(got) - float(r["usable"])) < .03


def test_judge_needs_two_clean_turns_and_leaves_at_once():
    j = X.Judge(X.Params())
    j.heard(heard(0))
    assert j.want == "LR"
    j.heard(heard(20))
    assert j.want == "HD"
    j.heard(heard(40, loss=.2, mode="HD"))
    assert j.want == "LR"
    j.heard(heard(43)), j.heard(heard(46))
    assert j.want == "LR"                                         # two clean turns, but inside the dwell time
    j.heard(heard(51))
    assert j.want == "HD"


def test_judge_does_not_take_a_missed_start_for_a_good_turn():
    j = X.Judge(X.Params())
    for t in range(0, 200, 10):
        j.heard(heard(t, holes=True))
    assert j.want == "LR"


@pytest.mark.parametrize("cls", [X.Directional, X.Symmetric, X.Hybrid])
def test_no_or_old_feedback_means_control_mode(cls):
    p = cls(X.Params())
    for t in range(0, 100, 10):                                    # hears the peer perfectly, is told nothing
        p.heard(heard(t))
        assert p.choose(t) == "LR"
    p.take(X.Report("HD", 100), 100), p.take(X.Report("HD", 101), 101)
    assert p.choose(105) == "HD" and p.choose(147) == "LR"


def test_reports_expire_with_their_evidence():
    p = X.Directional(X.Params())
    assert p.report(0) is None
    p.heard(heard(10))
    assert p.report(50) is not None and p.report(56) is None


def test_directions_are_independent_in_b_and_common_in_a():
    b, a = X.Directional(X.Params()), X.Symmetric(X.Params())
    for p in (a, b):
        p.heard(heard(0, loss=.5)), p.heard(heard(10, loss=.5)), p.take(X.Report("HD", 10), 10)
    assert b.choose(12) == "HD" and a.choose(12) == "LR"


def test_missing_feedback_scenario_stays_down_and_fp3_peer_is_never_sent_long_range_twice():
    c = V.Conversation("missing feedback 100 %", 1)
    assert {m for _, m in c.run(lambda s: X.Directional(X.Params()))} == {"LR"}
    c = V.Conversation("one FP3 peer", 1)
    sent = [m for i, m in c.run(lambda s: X.Directional(X.Params())) if c.turns[i][2] == 0]
    assert sent[-1] == "HD" and sent.count("LR") <= 2


def test_dead_direction_is_not_reported_as_confirmed():
    tr = scenarios()["one direction dead"](np.random.default_rng(1))
    r = [D.deliver(tr, 10 + 5 * i, 0, "position", "robust", np.random.default_rng(i)) for i in range(20)]
    assert sum(x[0] for x in r) >= 18 and not any(x[1] for x in r)
    assert not any(D.deliver(tr, 10 + 5 * i, 1, "position", "robust", np.random.default_rng(i))[0] for i in range(20))


def test_combining_law_fits_the_measured_copies():
    e = []
    for r in rows("data_frames.csv"):
        c, n = float(r["cn0_dbhz"]), int(r["copies"])
        if n > 1 and .05 < float(r["frame_right"]) < .9:
            e.append(D.p_frame("robust", c + D.GAIN * np.log10(n)) - float(r["frame_right"]))
    assert len(e) >= 6 and abs(np.mean(e)) < .12


def test_recognition_rule():
    rec = np.zeros(6, phy.REC)
    rec["t"], rec["chosen"] = 1000000 + 40000 * np.arange(6), [-1, 0, 1, -1, 1, 1]
    rec["bits"][:, 0] = np.array([0, 3, 4, 0, 7, 7]) << 4          # places in the record: 4 at frame 2, 6 is due at frame 4, 7 at frame 5
    assert first(rec, 1, False)[0] == 0 and first(rec, 2, False)[0] == 1
    f, t = first(rec, 2, True)
    assert f == 1 and abs(t - .2) < 1e-9                            # 0-1 disagree in format, 2-4 in place; 2-5 agree
    ar4 = next(r for r in rows("recognition.csv") if r["sent"] == "all voice modes" and r["rule"] == "2 agree + place")
    assert int(ar4["transmissions"]) >= 30000 and float(ar4["wrong_share_upper95"]) <= 1e-4


@pytest.mark.skipif(not phy.available(), reason="libprobe.so needs the prepared firmware tree")
@pytest.mark.parametrize("key", ["std", "hd", "c32k7", "mbe24r3", "c16x2"])
def test_real_modem_receives_every_format(key):
    r = np.random.default_rng(1)
    s, info, start = phy.call(key, 40, r)
    rec, _ = phy.run(phy.signal(s, 60, r), [key], 25, 12)
    m = phy.match(rec, key, 0, info, start)
    assert (m == 2).mean() > .95 and (m == 3).sum() == 0


def test_defaults_match_the_c_header():
    h = (HERE / "native" / "lr.h").read_text()
    p = X.Params()
    for name, v in (("LK_STALE_MS", int(p.stale_s * 1000)), ("LK_DWELL_MS", int(p.dwell_s * 1000)), ("LK_UP_TURNS", p.up_turns)):
        assert f"#define {name}\t{v}u" in h
    assert dataclasses.asdict(p)["modes"] == ("LR", "HD")
