#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Quality-aware comparison: fixed modes, a person, a person with an advisor, controllers A/B/C, and the bound, under any quality curve. SIMULATION. Parts:
  run      conversations -> results/quality_time.csv (seconds by mode and loss) and results/quality_facts.csv (switching, recovery, HD kept, information)
  value    curves/*.json over that -> results/quality_value.csv          add a curve file and run only this
  ratio    how good must long range be? sweep of its clean value against HD's -> results/quality_ratio.csv
usage: quality.py [part ...] | quality.py wordtest ANALYSIS.json OUT.json    turn a word-test result into a curve file"""
import csv, json, sys, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alink import HERE, convo as C, policy as X, quality as Q, service as V  # noqa: E402

SEEDS = 40
P = X.Params()
FIXED = {"fixed HD": "HD", "fixed long range": "LR", "fixed Codec2 1600": "LR16"}
RATIOS = np.round(np.arange(.3, 1.01, .05), 2)
SHAPE = Q.load(HERE / "curves" / "hyp_robust_as_good.json").q("HD") / .9
NAMES = [n for n in C.scenarios() if n != "one FP3 peer"]                     # there only HD can be used


def makers(seed):
    return {**{k: (lambda st, m=m: X.Fixed(m)) for k, m in FIXED.items()}, "manual": lambda st: Q.Manual(seed * 2 + st), "advisor and a person": lambda st: Q.Assisted(P, seed * 2 + st),
            "HD-first advisor and a person": lambda st: Q.HdFirst(seed * 2 + st), "HD-first rule, automatic": lambda st: Q.HdFirst(seed * 2 + st, 1.),
            **{k: (lambda st, f=X.ADAPTIVE[k]: f(P)) for k in ("A symmetric", "B directional", "C hybrid")}}


def ratio_table(r, r16=None):
    return np.stack([SHAPE, SHAPE * r, SHAPE * (r * .5 if r16 is None else r16)])


def conv(a):
    name, seed = a
    c = C.Conversation(name, seed)
    text = [V.exchange(c.tr, t, w, "text", np.random.default_rng([seed, i, 72]), t + n, dead=lambda s: any(b <= s < b + 10 for b, _ in c.tr.reboot)).delivered for i, (t, n, w) in enumerate(c.turns)]
    out = {}
    runs = {k: c.run(m) for k, m in makers(seed).items()}
    runs.update({f"bound: {q.name}": Q.best(c, q.table()) for q in Q.all_curves()}, **{f"bound: ratio {r:g}": Q.best(c, ratio_table(r)) for r in RATIOS})
    for k, sent in runs.items():
        h = Q.seconds(c, sent)
        if k.startswith("bound: ratio"):
            out[k] = h, None
            continue
        s = C.score(c, sent)
        share = np.array([c.blocks(i, m).mean() for i, m in sent])
        able = [m == "HD" for i, m in sent if c.blocks(i, "HD").mean() >= .9]
        out[k] = h, [s["usable"], s["worst_direction"], s["longest_gap_s"], s["changes_per_min"], s["recovery_down_s"], s["recovery_up_s"], np.mean(able) if able else np.nan, np.mean(share >= .5), np.mean((share >= .5) | np.array(text))]
    return name, out


FACTS = ("usable", "worst_direction", "longest_gap_s_mean", "changes_per_min", "recovery_down_s", "recovery_up_s", "HD_kept_where_HD_works", "turns_understood_by_voice", "turns_through_with_text_fallback_bound")


def run():
    acc = {}
    with Pool(4) as p:
        for n, o in p.imap_unordered(conv, [(n, s) for s in range(SEEDS) for n in NAMES], chunksize=4):
            for k, (h, f) in o.items():
                a = acc.setdefault((n, k), [0, []])
                a[0] = a[0] + h
                a[1].append(f)
    keys = sorted(acc, key=lambda k: NAMES.index(k[0]))
    with open(HERE / "results" / "quality_time.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["scenario", "algorithm", "mode", *(f"lost_{i}_of_25" for i in range(26))])
        for k in keys:
            for m, h in zip(Q.MODES, acc[k][0]):
                if h.any():
                    w.writerow([*k, m, *h.astype(int)])
    with open(HERE / "results" / "quality_facts.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["scenario", "algorithm", "conversations", *FACTS])
        for k in keys:
            if acc[k][1][0]:
                v = np.array(acc[k][1], float)
                w.writerow([*k, len(v), *(round(float(np.nanmean(x)), 4) if not np.isnan(x).all() else "" for x in v.T)])


def read():
    t = {}
    with open(HERE / "results" / "quality_time.csv") as f:
        for r in csv.DictReader(f):
            t.setdefault((r["scenario"], r["algorithm"]), np.zeros((3, 26)))[Q.MODES.index(r["mode"])] = [float(r[f"lost_{i}_of_25"]) for i in range(26)]
    return t


def worth(h, table):
    return float((h * table).sum() / h.sum())


REAL = ("manual", "advisor and a person", "HD-first advisor and a person", "HD-first rule, automatic", "A symmetric", "B directional", "C hybrid")


def value(curves=None):
    t, rows = read(), []
    for c in curves or Q.all_curves():
        tab = c.table()
        tot = {}
        for n in NAMES:
            v = {k: worth(t[n, k], tab) for k in (*FIXED, *REAL)}
            if (n, f"bound: {c.name}") in t:
                v["bound"] = worth(t[n, f"bound: {c.name}"], tab)
            best = max(FIXED, key=v.get)
            for k, x in v.items():
                rows.append([c.name, c.kind, n, k, round(x, 4), best, round(x / v[best] - 1, 4) if v[best] > .01 else ""])
                tot.setdefault(k, []).append(x)
        m = {k: float(np.mean(x)) for k, x in tot.items()}
        best = max(FIXED, key=m.get)
        rows += [[c.name, c.kind, "MEAN OF SCENARIOS", k, round(x, 4), best, round(x / m[best] - 1, 4)] for k, x in m.items()]
    with open(HERE / "results" / "quality_value.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["curve", "kind_of_curve", "scenario", "algorithm", "value", "best_fixed", "against_best_fixed"])
        w.writerows(rows)


def ratio():
    t, rows = read(), []
    for r in RATIOS:
        tab = ratio_table(r)
        fix = [k for k in FIXED if k != "fixed Codec2 1600"]
        v = {k: [worth(t[n, k if k != "bound" else f"bound: ratio {r:g}"], tab) for n in NAMES] for k in (*fix, *REAL, "bound")}
        m = {k: float(np.mean(x)) for k, x in v.items()}
        top = [max(v[k][i] for k in fix) for i in range(len(NAMES))]
        for k in v:
            d = [x / b - 1 for x, b in zip(v[k], top) if b > .01]
            rows.append([r, k, round(m[k], 4), max(fix, key=m.get), round(m[k] / max(m[q] for q in fix) - 1, 4), sum(x >= .10 for x in d), sum(x < -.05 for x in d), round(min(d), 4)])
    with open(HERE / "results" / "quality_ratio.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["long_range_value_over_HD", "algorithm", "mean_value", "best_single_fixed_mode", "against_it", "scenarios_10pct_better_than_every_fixed", "scenarios_over_5pct_worse_than_best_fixed", "worst_scenario"])
        w.writerows(rows)


if __name__ == "__main__":
    if sys.argv[1:2] == ["wordtest"]:
        q = Q.from_wordtest(sys.argv[2])
        Path(sys.argv[3]).write_text(json.dumps({"name": q.name, "kind": q.kind, "source": q.source, "points": q.points, "assumed": q.assumed}, indent=1), encoding="utf-8")
        sys.exit(print(q.kind, sys.argv[3]))
    for x in sys.argv[1:] or ("run", "value", "ratio"):
        s = time.time()
        {"run": run, "value": value, "ratio": ratio}[x]()
        print(x, round(time.time() - s), "s", flush=True)
