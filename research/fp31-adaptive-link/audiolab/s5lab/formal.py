# SPDX-License-Identifier: MIT
"""The formal Hebrew word test: corpus check, balanced blind sessions in the Audio Lab's own page, blind review of spelling questions, analysis.
Protocol: docs/HEBREW_WORD_TEST_V2.md. Everything stays on this computer.

  python -m s5lab.formal check   corpus.csv WAVS                          is the corpus complete and balanced?
  python -m s5lab.formal session corpus.csv WAVS --listener 1 [--design core] [--part 1]    one listener's blind session (part 1 or 2)
  python -m s5lab.formal review  OUT.csv                                  spelling questions of all sessions, without codec or listener
  python -m s5lab.formal analyse OUT.json [--scored A.csv B.csv]          scores, intervals, effort, missing answers, decisions
WAVS holds <item_id>.wav."""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import random
import secrets
import sys
import zlib
from pathlib import Path

import numpy as np

from . import audio, build, codecs, design, hebtext, loss, pilot, store

HEAD = ["item_id", "list", "target", "accepted", "carrier", "sentence", "speaker", "syllables", "pair_class"]
BLANK = "_____"


def read_corpus(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        if not r.fieldnames or set(HEAD) - set(r.fieldnames):
            raise ValueError(f"missing columns: {sorted(set(HEAD) - set(r.fieldnames or []))}")
        return [{k: (v or "").strip() for k, v in x.items() if k} for x in r if not (x["item_id"] or "").startswith("EXAMPLE")]


def check(corpus, wavs, d=design.CORE):
    """-> list of problems; empty when the test may start."""
    bad, seen = [], {}
    by = collections.defaultdict(list)
    for x in corpus:
        by[x["list"]].append(x)
        k = tuple(hebtext.words(x["target"]))
        if len(k) != 1:
            bad.append(f"{x['item_id']}: target must be one word")
        if k in seen:
            bad.append(f"{x['item_id']}: the word of {seen[k]} again")
        seen[k] = x["item_id"]
        if x["sentence"].split().count(x["target"]) != 1:
            bad.append(f"{x['item_id']}: the sentence must hold the target once, as a word of its own")
        if x["carrier"] not in ("neutral", "unpredictable"):
            bad.append(f"{x['item_id']}: carrier")
        if wavs is not None and not (Path(wavs) / f"{x['item_id']}.wav").exists():
            bad.append(f"{x['item_id']}: no recording")
    if len({x["item_id"] for x in corpus}) != len(corpus):
        bad.append("an item_id is used twice")
    if sorted(by) != sorted(str(i + 1) for i in range(d.lists)):
        bad.append(f"lists must be 1..{d.lists}, found {len(by)}")
    for k, v in by.items():
        if len(v) != d.words:
            bad.append(f"list {k}: {len(v)} words instead of {d.words}")
        if len({x["speaker"] for x in v}) != 1:
            bad.append(f"list {k}: one speaker a list")
        if abs(2 * sum(x["carrier"] == "neutral" for x in v) - len(v)) > 1:
            bad.append(f"list {k}: half the sentences neutral, half unpredictable")
    n = collections.Counter(v[0]["speaker"] for v in by.values())
    if n and (len(n) < 4 or max(n.values()) != min(n.values())):
        bad.append(f"at least four speakers with equally many lists, found {dict(n)}")
    return bad


def assignment(corpus, listener, d=design.CORE):
    """[(item, condition)] for one listener, numbered from 1, in the order heard. Every item at most once; mixed item by item."""
    out = [(x, d.slot(listener - 1, int(x["list"]) - 1)) for x in corpus]
    out = [(x, c) for x, c in out if c]
    random.Random(f"{d.name}/{listener}").shuffle(out)
    return out


def session(corpus, wavs, listener, d=design.CORE, part=None, parts=2):
    a = assignment(corpus, listener, d)
    if part:
        a = a[(part - 1) * len(a) // parts:part * len(a) // parts]
    r = random.Random(secrets.randbits(64))
    ask = set(r.sample(range(len(a)), len(a) // 3))                          # effort on a random third: rating every word would tire
    sid = secrets.token_hex(6)
    folder = pilot._dir(sid)
    (folder / "audio").mkdir(parents=True)
    trials = []
    for i, (x, (codec, kind, rate)) in enumerate(a):
        w, fs = audio.read_wav((Path(wavs) / f"{x['item_id']}.wav").read_bytes())
        ref = audio.to_pcm(audio.to_8k(w, fs))
        ref = np.pad(ref, (0, -len(ref) % codecs.UNIT))
        codec = None if codec == "original" else codec
        # the losses belong to the item, not to the codec: every listener who hears it at this rate loses the same frames
        p = loss.pattern(len(ref) // codecs.UNIT, kind, rate, zlib.crc32(f"{x['item_id']}/{kind}/{rate}".encode()))
        clean = {codec: codecs.roundtrip(codec, ref)} if codec else {}
        ver = {(None,): ref, **({(codec,): codecs.roundtrip(codec, ref, p)} if codec else {})}
        pcm = audio.match(ref, clean, ver)[0][codec,]
        t = {"id": secrets.token_hex(8), "clip": x["item_id"], "clip_name": x["item_id"], "codec": codec, "condition": f"{kind}/{rate:g}", "loss": loss.describe(p), "words": True, "text": x["target"],
             "accepted": x["accepted"], "speaker": x["speaker"], "list": x["list"], "carrier": x["carrier"], "ask": ["effort"] if i in ask else [], "once": True,
             "prompt": " ".join(BLANK if w == x["target"] else w for w in x["sentence"].split())}
        f = folder / "audio" / f"{t['id']}.wav"
        f.write_bytes(audio.wav_bytes(pcm))
        os.utime(f, (0, 0))
        trials.append(t)
    pilot._key(sid, {"kind": "formal", "design": d.name, "listener": listener, "trials": trials, "minutes": round(len(trials) * 10.3 / 60, 1), "gains_db": {}, "seed": None,
                     "codecs": {c: {"commit": build.MANIFEST["groups"][k["group"]]["commit"], "origin": k["origin"]} for c, k in codecs.CODECS.items()}})
    store.write_json(folder / "session.json", {"id": sid, "kind": "formal", "created": store.now(), "listener": f"L{listener:02d}", "gear": "", "state": "open", "answers": {}})
    return sid


def judge(target, accepted, typed):
    """2 right, 1 a spelling question, 0 wrong. Up to three typed words; the best of them counts."""
    ok = [hebtext.words(x) for x in [target, *accepted.split("|")] if x.strip()]
    got = hebtext.words(typed)
    return max((hebtext.compare(a[0], g) for a in ok for g in got[:3]), default=0)


def answers():
    """Every answer of every closed or running formal session. typed None = missing (skipped, or never played)."""
    out, d = [], store.data() / "sessions"
    for p in sorted(d.iterdir()) if d.exists() else []:
        s = store.read_json(p / "session.json", {})
        if s.get("kind") != "formal":
            continue
        k = pilot._key(p.name)
        for t in k["trials"]:
            a = s["answers"].get(t["id"])
            if a is None and s["state"] == "open":
                continue                                                    # not reached yet
            typed = a and a["typed"]
            out.append({"id": t["id"], "design": k["design"], "listener": k["listener"], "item": t["clip"], "list": t["list"], "speaker": t["speaker"], "carrier": t["carrier"], "codec": t["codec"] or "original",
                        "condition": t["condition"], "target": t["text"], "typed": typed, "score": None if typed is None else judge(t["text"], t["accepted"], typed), "effort": a and a["effort"]})
    return out


def review(path, rows):
    """Spelling questions once each, in random order, with nothing that tells codec, loss or listener."""
    q = sorted({(r["target"], " ".join(hebtext.words(r["typed"]))) for r in rows if r["score"] == 1})
    random.SystemRandom().shuffle(q)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["target", "typed", "same_sound_and_word (1 or 0)"])
        w.writerows([*x, ""] for x in q)
    return len(q)


def read_scores(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = list(csv.reader(f))[1:]
    if any(x[2].strip() not in ("0", "1") for x in r):
        raise ValueError(f"{path}: every row needs 0 or 1")
    return {(x[0], x[1]): int(x[2]) for x in r}


def kappa(a, b):
    k = sorted(set(a) & set(b))
    if not k:
        return None
    x, y = np.array([a[i] for i in k]), np.array([b[i] for i in k])
    e = x.mean() * y.mean() + (1 - x.mean()) * (1 - y.mean())
    return float(((x == y).mean() - e) / (1 - e)) if e < 1 else 1.


def _pairs(rows, value):
    """rows -> listeners x items matrices of value and condition index"""
    L, I, C = (sorted({r[k] for r in rows}) for k in ("listener", "item", "cond"))
    y, c = np.full((len(L), len(I)), np.nan), np.full((len(L), len(I)), -1)
    lst = {r["item"]: r["list"] for r in rows}
    li, ii, ci = ({v: n for n, v in enumerate(s)} for s in (L, I, C))
    for r in rows:
        if r[value] is not None:
            y[li[r["listener"]], ii[r["item"]]], c[li[r["listener"]], ii[r["item"]]] = r[value], ci[r["cond"]]
    return y, c, np.array([lst[i] for i in I]), C


def _mean(y, c, k, lists):
    m = c == k
    if not m.any():
        return None
    if len(y) < 2:
        return {"mean": round(float(y[m].mean()), 4), "low95": None, "high95": None, "n": int(m.sum())}
    v, df = design.two_way(np.where(m, np.nan_to_num(y) - y[m].mean(), 0.), m / m.sum(), np.arange(len(y)), np.unique(lists, return_inverse=True)[1])
    h = design.t975(df) * float(np.sqrt(v))
    e = float(y[m].mean())
    return {"mean": round(e, 4), "low95": round(e - h, 4), "high95": round(e + h, 4), "n": int(m.sum())}


HD, LR, C16 = (f"{c} none/0" for c in ("imbe_4400", "mbe_2400", "codec2_1600"))
PLANNED = (("clean long range / HD", LR, HD, "ratio"), ("Codec2 1600 / MBE 2400, clean", C16, LR, "ratio"), ("MBE 2400: 10 % loss - clean", "mbe_2400 isolated/0.1", LR, "difference"),
           ("MBE 2400: 20 % loss - clean", "mbe_2400 isolated/0.2", LR, "difference"))


def analyse(rows, scored=(), min_listeners=10):
    """Predeclared analysis. Spelling questions count as the scorers agreed; without scorers, or where they differ, as wrong, and the other
    reading is reported beside it. Missing answers are left out and counted; a second result counts them as wrong."""
    s = [read_scores(p) for p in scored]
    agree = {k: s[0][k] for k in s[0] if all(q.get(k) == s[0][k] for q in s)} if s else {}
    def right(r, open_as):                                                  # noqa: E306
        if r["score"] is None or r["score"] != 1:
            return None if r["score"] is None else r["score"] / 2
        return float(agree.get((r["target"], " ".join(hebtext.words(r["typed"]))), open_as))
    out = {"listeners": len({r["listener"] for r in rows}), "spelling_rules": hebtext.RULES, "scorer_agreement_kappa": kappa(*s) if len(s) == 2 else None,
           "open_spelling_questions": sum(r["score"] == 1 and (r["target"], " ".join(hebtext.words(r["typed"]))) not in agree for r in rows)}
    for r in rows:
        r["cond"] = f"{r['codec']} {r['condition']}"
        r["main"], r["lenient"] = right(r, 0), right(r, 1)
        r["missing_wrong"] = 0. if r["main"] is None else r["main"]
    y, c, lists, C = _pairs(rows, "main")
    alt = {k: _pairs(rows, k) for k in ("lenient", "missing_wrong")}
    eff = _pairs(rows, "effort")
    out["conditions"] = {}
    for i, k in enumerate(C):
        g = [r for r in rows if r["cond"] == k]
        miss = sum(r["main"] is None for r in g)
        out["conditions"][k] = {"words": _mean(y, c, i, lists), **{f"words_{a}": _mean(v[0], v[1], i, v[2]) for a, v in alt.items()}, "effort_1_to_5": _mean(eff[0], eff[1], i, eff[2]),
                                "effort_shares": [sum(r["effort"] == q for r in g) for q in (1, 2, 3, 4, 5)], "missing": miss, "missing_share": round(miss / len(g), 4)}
    out["comparisons"] = {}
    for name, a, b, how in PLANNED:
        if a in C and b in C and out["listeners"] > 1:
            i, j = C.index(a), C.index(b)
            e = design.interval(y, c, i, j, lists, how)
            f = design.interval(eff[0], eff[1], i, j, eff[2]) if (eff[1] == i).any() and (eff[1] == j).any() else None
            out["comparisons"][name] = {"kind": how, "estimate": round(e[0], 4), "low95": round(e[1], 4), "high95": round(e[2], 4), "effort_difference": f and [round(x, 3) for x in f]}
    small = out["listeners"] < min_listeners
    out["confidence"] = f"NONE: {out['listeners']} listener(s); intervals are not valid below {min_listeners}" if small else "95 % intervals over listeners and lists"
    out["decisions"] = decide(out) if not small else ["no decision from so few listeners"]
    return out


def decide(o):
    """The table of the protocol, as code."""
    q, out = o["comparisons"], []
    r = q.get("clean long range / HD")
    if r:
        e = r["estimate"]
        out.append(f"long range has {e:.0%} of HD's word score: " + ("STOP, robust data only" if e < .6 else "INTERMEDIATE, see the 60-80 % rule" if e < .8 else
                                                                      "GO ON" if r["low95"] >= .7 else "80 % reached but the interval goes under 70 %: add listeners once, up to 40"))
    r = q.get("Codec2 1600 / MBE 2400, clean")
    if r:
        out.append("reopen Codec2 1600" if r["estimate"] >= .8 else "Codec2 1600 stays closed")
    a, b = q.get("MBE 2400: 10 % loss - clean"), q.get("MBE 2400: 20 % loss - clean")
    if a and b:
        out.append("the 10 % rule stands" if a["estimate"] > -.10 and b["estimate"] < -.20 else "repeat the simulation with the measured curve")
    worst = max((v["missing_share"] for v in o["conditions"].values()), default=0)
    if worst > .05:
        out.append(f"WARNING: up to {worst:.0%} missing in a condition: repeat those lists with a new listener before deciding")
    return out


def main(argv=None):
    p = argparse.ArgumentParser(prog="s5lab.formal", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="do", required=True)
    for n in ("check", "session"):
        x = q.add_parser(n)
        x.add_argument("corpus")
        x.add_argument("wavs")
        x.add_argument("--design", choices=design.DESIGNS, default="core")
        if n == "session":
            x.add_argument("--listener", type=int, required=True)
            x.add_argument("--part", type=int, choices=(1, 2))
    q.add_parser("review").add_argument("out")
    x = q.add_parser("analyse")
    x.add_argument("out")
    x.add_argument("--scored", nargs="*", default=[])
    a = p.parse_args(argv)
    if a.do in ("check", "session"):
        c, d = read_corpus(a.corpus), design.DESIGNS[a.design]
        bad = check(c, a.wavs, d)
        if bad:
            print("\n".join(bad[:40]) + (f"\n... {len(bad)} problems" if len(bad) > 40 else ""))
            return 1
        print(f"corpus complete: {len(c)} words")
        if a.do == "session":
            build.ensure()
            print("session", session(c, a.wavs, a.listener, d, a.part), "is ready: open the Audio Lab and press continue")
    elif a.do == "review":
        print(review(a.out, answers()), "spelling questions")
    else:
        rows = answers()
        if not rows:
            print("no formal answers here")
            return 1
        r = analyse(rows, a.scored)
        Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print("\n".join([r["confidence"], *r["decisions"]]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
