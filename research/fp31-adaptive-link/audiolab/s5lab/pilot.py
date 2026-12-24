# SPDX-License-Identifier: MIT
"""The blind listening pilot. The browser gets random trial names and equally long files; which codec was played stays here until the session is closed.
One listener: exploratory only, no confidence statement is made from it."""
from __future__ import annotations

import base64
import collections
import csv
import io
import json
import os
import random
import re
import secrets
import zlib

import numpy as np

from . import audio, build, codecs, hebtext, loss, store

CONDITIONS = {"clean": ("none", 0.0, "נקי"), "loss5": ("isolated", .05, "5% אובדן, בודדים"), "loss10": ("isolated", .10, "10% אובדן, בודדים"),
              "loss20": ("isolated", .20, "20% אובדן, בודדים"), "burst": ("burst", .10, "10% אובדן, רצפים של 200 מ״ש")}
RATINGS = ("quality", "intelligibility", "effort")
NOTE = "One listener, exploratory. Not a measurement of intelligibility and no statistical confidence."
SID = re.compile(r"[0-9a-f]{12}")


def render(cid, wanted, seed):
    """wanted: [(codec or None, kind, rate)] of one clip -> {key: (pcm, loss facts)}, levels matched by audio.match."""
    ref = store.load(cid)
    ref = np.pad(ref, (0, -len(ref) % codecs.UNIT))
    n = len(ref) // codecs.UNIT
    clean = {c: codecs.roundtrip(c, ref) for c in {w[0] for w in wanted} - {None}}
    ver, facts = {(None, "none", 0.0): ref}, {}
    for c, kind, rate in wanted:
        p = loss.pattern(n, kind, rate, seed)
        ver[c, kind, rate] = ref if c is None else clean[c] if not p.any() else codecs.roundtrip(c, ref, p)
        facts[c, kind, rate] = loss.describe(p)
    out, gains = audio.match(ref, clean, ver)
    return {k: (out[k], facts[k]) for k in facts}, gains


def seconds(cid):
    return len(store.load(cid)) / audio.FS


def _order(trials, rng):
    """Random, without the same clip twice in a row where that can be had."""
    best = None
    for _ in range(300):
        rng.shuffle(trials)
        same = sum(a["clip"] == b["clip"] for a, b in zip(trials, trials[1:]))
        if best is None or same < best[0]:
            best = same, list(trials)
        if not same:
            break
    return best[1]


def plan(clip_ids, codec_ids, conditions, minutes, rng):
    """-> trials (first one practice), estimated minutes. Within a round every codec is heard in the same condition on the same clip."""
    ids = list(clip_ids)
    rng.shuffle(ids)
    dur = {c: seconds(c) for c in ids}
    text = {c: v for c, v in store.clips().items() if c in dur and v["text"] and not v["known"]}
    each = 13 + 1.4 * sum(dur.values()) / len(dur)
    cells = len(codec_ids) * len(conditions)
    rounds = max(1, int((minutes * 60 - each - 14 * len(text)) // ((cells + 1) * each)))
    out, used = [], collections.Counter()
    for r in range(rounds):
        out.append({"clip": ids[r % len(ids)], "codec": None, "condition": "clean"})
        for cond in rng.sample(conditions, len(conditions)):
            cid = min(ids, key=lambda i: (used[cond, i], used[i]))          # the clip least heard in this condition, then the least heard
            used.update([(cond, cid), cid])
            out += [{"clip": cid, "codec": c, "condition": cond} for c in codec_ids]
    out = _order(out, rng)
    first = next((c for c in ids if c not in text), ids[0])
    out.insert(0, {"clip": first, "codec": rng.choice(codec_ids), "condition": "clean", "practice": True})
    heard = {first}
    for t in out:
        t["words"] = t["clip"] in text and t["clip"] not in heard        # only a sentence heard for the first time can test hearing
        heard.add(t["clip"])
        t["id"] = secrets.token_hex(8)
    return out, (each * len(out) + 12 * sum(t["words"] for t in out)) / 60


def _dir(sid):
    if not SID.fullmatch(sid):
        raise KeyError(sid)
    return store.data() / "sessions" / sid


def _key(sid, obj=None):
    p = _dir(sid) / "sealed.key"            # not a secret from an expert; it only keeps an open folder from telling the answer
    if obj is not None:
        p.write_bytes(base64.b85encode(zlib.compress(json.dumps(obj, ensure_ascii=False).encode())))
        return obj
    return json.loads(zlib.decompress(base64.b85decode(p.read_bytes())))


def estimate(clip_ids, codec_ids, conditions, minutes):
    t, m = plan(*check(clip_ids, codec_ids, conditions, minutes), random.Random(1))
    return {"trials": len(t), "minutes": round(m, 1), "words": sum(x["words"] for x in t)}


def check(clip_ids, codec_ids, conditions, minutes):
    have, ok = store.clips(), codecs.available()
    if not clip_ids or not codec_ids or not conditions or not set(clip_ids) <= set(have) or len(clip_ids) > 60:
        raise ValueError("יש לבחור לפחות קטע אחד, קודק אחד ומצב אחד")
    if not set(codec_ids) <= set(ok):
        raise ValueError("נבחר קודק שאינו זמין")
    if not set(conditions) <= set(CONDITIONS):
        raise ValueError("condition")
    # the caller's order must not matter
    return sorted(set(clip_ids)), [c for c in codecs.CODECS if c in codec_ids], [c for c in CONDITIONS if c in conditions], min(30, max(5, float(minutes)))


def new(clip_ids, codec_ids, conditions, minutes=12, listener="", gear=""):
    args = check(clip_ids, codec_ids, conditions, minutes)
    seed = secrets.randbits(48)
    trials, mins = plan(*args, random.Random(seed))
    sid = secrets.token_hex(6)
    d = _dir(sid)
    (d / "audio").mkdir(parents=True)
    gains = {}
    for cid in args[0]:
        mine = [t for t in trials if t["clip"] == cid]
        if mine:
            got, gains[cid] = render(cid, list({(t["codec"], *CONDITIONS[t["condition"]][:2]) for t in mine}), [seed, args[0].index(cid)])
            for t in mine:
                pcm, t["loss"] = got[(t["codec"], *CONDITIONS[t["condition"]][:2])]
                t["pcm"] = pcm
    names = store.clips()
    for t in trials:
        p = d / "audio" / f"{t['id']}.wav"
        p.write_bytes(audio.wav_bytes(t.pop("pcm")))
        os.utime(p, (0, 0))
        t["text"], t["clip_name"] = names[t["clip"]]["text"], names[t["clip"]]["name"]
    _key(sid, {"seed": seed, "trials": trials, "gains_db": gains, "minutes": round(mins, 1),
               "codecs": {c: {"commit": build.MANIFEST["groups"][codecs.CODECS[c]["group"]]["commit"], "origin": codecs.CODECS[c]["origin"]} for c in args[1]}})
    store.write_json(d / "session.json", {"id": sid, "created": store.now(), "listener": str(listener)[:60], "gear": str(gear)[:120], "state": "open", "answers": {}})
    return sid


def _session(sid):
    s = store.read_json(_dir(sid) / "session.json", None)
    if s is None:
        raise KeyError(sid)
    return s


def public(sid):
    """What the listener's page may know."""
    s, k = _session(sid), _key(sid)
    return {"id": sid, "state": s["state"], "minutes": k["minutes"], "answered": len(s["answers"]),
            "trials": [{"id": t["id"], "words": t["words"], "practice": bool(t.get("practice")), "done": t["id"] in s["answers"],
                        "ask": t.get("ask", list(RATINGS)), "once": bool(t.get("once")), "prompt": t.get("prompt", "")} for t in k["trials"]]}


def wav(sid, tid):
    if tid not in {t["id"] for t in _key(sid)["trials"]}:
        raise KeyError(tid)
    return (_dir(sid) / "audio" / f"{tid}.wav").read_bytes()


def answer(sid, tid, a):
    """One answer, once. A rating left out is stored as missing (null), never as a number."""
    s = _session(sid)
    if s["state"] != "open" or tid in s["answers"]:
        raise ValueError("התשובה כבר נשמרה")
    if tid not in {t["id"] for t in _key(sid)["trials"]}:
        raise KeyError(tid)
    out = {}
    for r in RATINGS:
        v = a.get(r)
        if v is not None and v not in (1, 2, 3, 4, 5):
            raise ValueError(r)
        out[r] = v
    out["typed"] = None if a.get("typed") is None else str(a["typed"])[:2000]
    out["comment"], out["plays"], out["at"] = str(a.get("comment") or "")[:2000], int(a.get("plays") or 0), store.now()
    s["answers"][tid] = out
    store.write_json(_dir(sid) / "session.json", s)


def finish(sid):
    s = _session(sid)
    if s["state"] == "open":
        s.update(state="closed", closed=store.now(), complete=len(s["answers"]) == len(_key(sid)["trials"]))
        store.write_json(_dir(sid) / "session.json", s)


def rows(sid):
    """The opened session, one row per trial in the order heard. Only after it is closed."""
    s = _session(sid)
    if s["state"] != "closed":
        raise PermissionError("המבחן עדיין פתוח")
    if s.get("kind") == "formal":
        raise PermissionError("תוצאות המבחן הרשמי נפתחות רק בסיום, על ידי מי שמנהל אותו")
    out = []
    for i, t in enumerate(_key(sid)["trials"]):
        a = s["answers"].get(t["id"], {})
        r = {"session": sid, "listener": s["listener"], "order": i, "practice": bool(t.get("practice")), "clip": t["clip"], "clip_name": t["clip_name"],
             "codec": t["codec"] or "original", "condition": t["condition"], "lost_pct": t["loss"]["lost_pct"], "longest_ms": t["loss"]["longest_ms"],
             **{q: a.get(q) for q in RATINGS}, "word_task": t["words"], "words": None, "correct": None, "review": None, "text": "", "typed": a.get("typed"),
             "comment": a.get("comment", ""), "plays": a.get("plays"), "answered": bool(a)}
        if t["words"] and a.get("typed") is not None:                 # skipped word tasks are missing, an empty answer is zero words
            w = hebtext.score(t["text"], a["typed"])
            r.update(words=w["words"], correct=w["correct"], review=w["review"], text=t["text"])
        out.append(r)
    return out


def table(all_rows):
    """Means per codec and condition, without practice trials. n is the number of answers behind each mean."""
    cells = {}
    for r in all_rows:
        if r["answered"] and not r["practice"]:
            cells.setdefault((r["codec"], r["condition"]), []).append(r)
    out = []
    for c in ["original", *codecs.CODECS]:
        for k in CONDITIONS:
            g = cells.get((c, k))
            if g:
                w = [r for r in g if r["words"]]
                row = {"codec": c, "condition": k, "n": len(g)}
                for q in RATINGS:
                    v = [r[q] for r in g if r[q] is not None]
                    row[q], row[q + "_n"] = (round(sum(v) / len(v), 2) if v else None), len(v)
                row["words"], row["correct"], row["review"] = (sum(r[x] for r in w) for x in ("words", "correct", "review"))
                out.append(row)
    return out


def sessions():
    d = store.data() / "sessions"
    out = [_session(p.name) for p in d.iterdir() if SID.fullmatch(p.name) and (p / "session.json").exists()] if d.exists() else []
    return sorted(({"id": s["id"], "created": s["created"], "listener": s["listener"], "state": s["state"], "kind": s.get("kind", "pilot"), "answered": len(s["answers"])} for s in out), key=lambda s: s["created"])


def export(sid, kind):
    r, s, k = rows(sid), _session(sid), _key(sid)
    if kind == "json":
        return json.dumps({"note": NOTE, "session": {x: s.get(x) for x in ("id", "created", "closed", "complete", "listener", "gear")}, "codecs": k["codecs"], "gains_db": k["gains_db"],
                           "seed": k["seed"], "spelling_rules": hebtext.RULES, "scales": {"quality": "5 excellent .. 1 bad", "intelligibility": "5 everything .. 1 nothing",
                                                                                         "effort": "5 no effort .. 1 not understood with any effort"},
                           "table": table(r), "trials": r}, ensure_ascii=False, indent=1).encode()
    f = io.StringIO()
    w = csv.DictWriter(f, list(r[0]))
    w.writeheader()
    for x in r:                             # a cell that a spreadsheet would run as a formula is stored as text
        w.writerow({a: "'" + b if isinstance(b, str) and b[:1] in "=+-@\t\r" and b else b for a, b in x.items()})
    return f.getvalue().encode("utf-8-sig")
