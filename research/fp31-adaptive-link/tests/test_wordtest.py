# SPDX-License-Identifier: MIT
"""The formal word test: assignment, blindness, scoring, analysis. The words here are random letters, not a corpus."""
import collections
import csv
import dataclasses
import itertools
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

LAB = Path(__file__).resolve().parents[1] / "audiolab"
sys.path.insert(0, str(LAB))

from s5lab import build, design, formal, hebtext, pilot, store  # noqa: E402

LETTERS = "בגדלמנספצר"


def corpus(d=design.CORE):
    w = ["".join(x) for x in itertools.islice(itertools.product(LETTERS, repeat=3), d.lists * d.words)]
    return [dict(item_id=f"w{i:03d}", list=str(i // d.words + 1), target=t, accepted="", carrier=("neutral", "unpredictable")[i % 2], sentence=f"המילה היא {t} עכשיו", speaker=f"S{i // d.words % 4}",
                 syllables="2", pair_class="") for i, t in enumerate(w)]


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "home", lambda: tmp_path)
    return tmp_path


def test_first_protocol_was_not_feasible():
    assert design.FIRST.check() == (False, 1740, 600)
    assert design.CORE.check() == (True, 600, 600) and design.BURST.check()[0]


@pytest.mark.parametrize("d", design.DESIGNS.values(), ids=lambda d: d.name)
def test_assignment_is_balanced(d):
    c, seen, spk = corpus(d), collections.Counter(), collections.Counter()
    for j in range(1, 21):
        a = formal.assignment(c, j, d)
        assert len({x["item_id"] for x, _ in a}) == len(a) == 600                                  # no word twice
        assert set(collections.Counter(k for _, k in a).values()) == {60}                           # sixty words a condition
        assert a == formal.assignment(c, j, d)
        for x, k in a:
            seen[x["list"], k] += 1
            spk[x["speaker"], k] += 1
    assert len(seen) == 200 and set(seen.values()) == {60} and len(set(spk.values())) == 1          # every list in every condition equally; speakers too


def test_corpus_check(tmp_path):
    c = corpus()
    assert formal.check(c, None) == []
    for change, word in ((dict(target="שתי מילים"), "one word"), (dict(target=c[1]["target"]), "again"), (dict(sentence="בלי"), "hold the target"), (dict(list="2"), "words instead"), (dict(speaker="X"), "one speaker")):
        assert any(word in p for p in formal.check([{**c[0], **change}, *c[1:]], None)), change
    assert any("no recording" in p for p in formal.check(c, tmp_path))
    t = Path(__file__).resolve().parents[1] / "wordtest" / "corpus_template.csv"
    assert formal.read_corpus(t) == [] and list(csv.reader(t.open(encoding="utf-8-sig")))[0] == formal.HEAD


def test_judge():
    assert [formal.judge("שולחן", "", x) for x in ("שולחן", "שלחן", "ה שולחן", "", "חלון")] == [2, 1, 2, 0, 0]
    assert formal.judge("צהריים", "צהרים|צוהריים", "צהרים") == 2


def test_session_is_blind(data, monkeypatch):
    if build.ensure():
        pytest.skip("codecs not built")
    d = dataclasses.replace(design.CORE, words=2)
    c, wavs = corpus(d), data / "wavs"
    wavs.mkdir()
    for x in c:
        shutil.copy(store.builtin()["b3"]["path"], wavs / f"{x['item_id']}.wav")
    assert formal.check(c, wavs, d) == []
    sid = formal.session(c, wavs, 3, d)
    p = pilot.public(sid)
    assert len(p["trials"]) == 40 and all(t["once"] and formal.BLANK in t["prompt"] for t in p["trials"]) and sum(t["ask"] == ["effort"] for t in p["trials"]) == 13
    text = json.dumps(p, ensure_ascii=False)
    assert not any(w in text for w in ("imbe", "mbe_", "codec2", "isolated", "original")) and not any(x["target"] in text for x in c)
    key = {t["id"]: t for t in pilot._key(sid)["trials"]}
    for i, t in enumerate(p["trials"]):
        if i != 5:                                                                                  # one never answered
            pilot.answer(sid, t["id"], {"effort": 4 if t["ask"] else None, "typed": None if i == 6 else key[t["id"]]["text"]})
    pilot.finish(sid)
    with pytest.raises(PermissionError):
        pilot.rows(sid)
    r = formal.answers()
    assert len(r) == 40 and sum(x["score"] is None for x in r) == 2 and all(x["score"] in (2, None) for x in r)
    a = formal.analyse(r)
    assert a["confidence"].startswith("NONE") and "no decision" in a["decisions"][0]


def fake(p, listeners=20, seed=3, d=design.CORE, spelling=0., missing=0.):
    r = np.random.default_rng(seed)
    y, c = design.simulate(d, listeners, np.array(p), r)
    out = []
    for i, x in enumerate(corpus(d)):
        for j in range(listeners):
            codec, kind, rate = d.conditions[c[j, i]]
            s, typed = 2 * y[j, i], x["target"]
            if s == 2 and r.uniform() < spelling:
                s = 1
            if r.uniform() < missing:
                s = typed = None
            out.append(dict(id="", design=d.name, listener=j + 1, item=x["item_id"], list=x["list"], speaker=x["speaker"], codec=codec, condition=f"{kind}/{rate:g}", target=x["target"], typed=typed, score=s,
                            effort=int(r.integers(1, 6)) if r.uniform() < .33 else None))
    return out


def test_analysis_finds_what_was_put_in():
    #          original HD   HD10 std  std10 MBE  MBE10 C16  C1610 MBE20
    p = [.95, .80, .72, .70, .60, .72, .66, .35, .28, .42]
    runs = [formal.analyse(fake(p, seed=s)) for s in range(8)]
    for d, q in zip(design.CORE.conditions, p):
        w = [a["conditions"][f"{d[0]} {d[1]}/{d[2]:g}"]["words"] for a in runs]
        assert all(x["n"] == 1200 and x["low95"] < x["mean"] < x["high95"] for x in w) and abs(np.mean([x["mean"] for x in w]) - q) < .05
    q = [a["comparisons"]["clean long range / HD"] for a in runs]
    assert sum(x["low95"] < .9 < x["high95"] for x in q) >= 7
    for word in ("GO ON", "stays closed", "10 % rule stands"):
        assert sum(any(word in x for x in a["decisions"]) for a in runs) >= 6, word


@pytest.mark.parametrize("lr,word", [(.40, "STOP"), (.56, "INTERMEDIATE")])
def test_decisions(lr, word):
    a = formal.analyse(fake([.95, .80, .72, .70, .60, lr, lr - .05, .35, .28, .2]))
    assert word in a["decisions"][0]


def test_missing_and_spelling(tmp_path):
    r = fake([.9, .8, .7, .7, .6, .7, .6, .4, .3, .4], spelling=.1, missing=.08)
    a = formal.analyse(r)
    w = a["conditions"]["imbe_4400 none/0"]
    assert w["words"]["n"] < 1200 and w["words_missing_wrong"]["n"] == 1200 and w["words_missing_wrong"]["mean"] < w["words"]["mean"] < w["words_lenient"]["mean"] and .05 < w["missing_share"] < .12
    assert any("missing" in x for x in a["decisions"]) and a["open_spelling_questions"] > 500
    n = formal.review(tmp_path / "q.csv", r)
    t = (tmp_path / "q.csv").read_text(encoding="utf-8-sig")
    assert n > 300 and not any(x in t for x in ("imbe", "mbe", "isolated", "listener"))
    rows = list(csv.reader((tmp_path / "q.csv").open(encoding="utf-8-sig")))
    for name, wrong in (("a", ()), ("b", (1, 2, 3))):
        with open(tmp_path / f"{name}.csv", "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([rows[0], *[[x[0], x[1], int(i not in wrong)] for i, x in enumerate(rows[1:])]])
    b = formal.analyse(r, [tmp_path / "a.csv", tmp_path / "b.csv"])
    assert b["scorer_agreement_kappa"] is not None and 0 < b["open_spelling_questions"] < 100 and b["conditions"]["imbe_4400 none/0"]["words"]["mean"] > w["words"]["mean"]


def test_interval_covers():
    """95 % intervals hold the truth about 95 % of the time, with listeners, words and speakers all varying."""
    k = design.CORE.conditions
    _, cover, half = design.power(design.CORE, 20, k.index(("mbe_2400", "none", 0.)), k.index(("imbe_4400", "none", 0.)), .65, .75, runs=60)
    assert cover >= .87 and .04 < half < .09
    assert hebtext.RULES == "he-norm-1"
