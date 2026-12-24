#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Two-way conversations: every policy and every fixed mode on the same channels. SIMULATION. Parts:
  main    all scenarios                 -> results/system.csv, system_pairs.csv, delivery.csv
  sweep   controller settings           -> results/controller_sweep.csv
  limit   what loss still counts as usable (5, 10, 20 %) -> results/usable_limit.csv
usage: system.py [part ...]"""
import csv, dataclasses, sys, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alink  # noqa: E402,F401
from alink import HERE, convo as V, data as D, policy as X  # noqa: E402
from alink.traces import MINUTES, scenarios  # noqa: E402

SEEDS = 40
MESSAGES = 6                                    # of each kind, in each direction, per conversation


THREE = X.Params(modes=("LR16", "LR", "HD"))
ADAPT = {**X.ADAPTIVE, "B, three modes": None}


def makers(p=X.Params()):
    return {**{k: (lambda st, m=m: X.Fixed(m)) for k, m in X.FIXED.items()}, **{k: (lambda st, f=f: f(p)) for k, f in X.ADAPTIVE.items()},
            "B, three modes": lambda st: X.Directional(THREE)}


def conv(a):
    name, seed, limit = a
    c = V.Conversation(name, seed, limit)
    out = {k: V.score(c, c.run(m)) for k, m in makers().items()}
    if not c.tr.fp3_peer:
        for q in ("raw", "words"):
            out[f"oracle ({q})"] = V.score(c, V.oracle(c, q))
    r = np.random.default_rng([seed, 991])
    dl = {}
    for kind in D.SIZES:
        for way in (0, 1):
            for i in range(MESSAGES):
                t, s = r.uniform(5, MINUTES * 60 - 40), int(r.integers(1 << 30))
                for how in ("robust", "fp3"):
                    dl.setdefault((kind, way, how), []).append(D.deliver(c.tr, t, way, kind, how, np.random.default_rng(s)))
    return name, seed, out, dl


def boot(x, r, n=2000):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if not x.size:
        return np.nan, np.nan, np.nan
    m = x[r.integers(0, x.size, (n, x.size))].mean(1)
    return x.mean(), *np.quantile(m, [.025, .975])


def main():
    acc, dl = {}, {}
    with Pool(4) as p:
        for name, seed, out, d in p.imap_unordered(conv, [(n, s, .10) for n in scenarios() for s in range(SEEDS)], chunksize=4):
            for k, v in out.items():
                acc.setdefault((name, k), {})[seed] = v
            for k, v in d.items():
                dl.setdefault((name, *k), []).extend(v)
    r = np.random.default_rng(1)
    names = list(scenarios())
    with open(HERE / "results" / "system.csv", "w", newline="") as f, open(HERE / "results" / "system_pairs.csv", "w", newline="") as g:
        w, z = csv.writer(f, lineterminator="\n"), csv.writer(g, lineterminator="\n")
        keys = list(next(iter(acc.values()))[0])
        w.writerow(["scenario", "algorithm", "conversations", *keys, "usable_lo95", "usable_hi95", "words_lo95", "words_hi95"])
        z.writerow(["scenario", "algorithm", "metric", "best_fixed", "best_fixed_value", "value", "relative_difference", "difference", "difference_lo95", "difference_hi95"])
        for n in names:
            algs = [k for (m, k) in acc if m == n]
            for k in algs:
                v = acc[n, k]
                m = {q: np.nanmean([v[s][q] for s in range(SEEDS)]) if not all(np.isnan(v[s][q]) for s in v) else np.nan for q in keys}
                m["longest_gap_s"] = max(v[s]["longest_gap_s"] for s in v)
                w.writerow([n, k, SEEDS, *(round(float(m[q]), 4) for q in keys), *(round(float(x), 4) for q in ("usable", "words_weighted") for x in boot([v[s][q] for s in range(SEEDS)], r)[1:])])
            for q in ("usable", "worst_direction", "both_ways", "words_weighted"):
                mean = lambda k: np.mean([acc[n, k][s][q] for s in range(SEEDS)])  # noqa: E731, B023
                best = max(X.FIXED, key=mean)
                for k in (*ADAPT, *(a for a in algs if a.startswith("oracle"))):
                    d = [acc[n, k][s][q] - acc[n, best][s][q] for s in range(SEEDS)]
                    z.writerow([n, k, q, best, round(mean(best), 4), round(mean(k), 4), round((mean(k) / mean(best) - 1) if mean(best) > 1e-3 else 0., 4), *(round(float(x), 4) for x in boot(d, r))])
    with open(HERE / "results" / "delivery.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["scenario", "kind", "direction", "how", "messages", "delivered", "confirmed", "seconds_median", "seconds_p95"])
        for k in sorted(dl, key=lambda k: (names.index(k[0]), *k[1:])):
            v = np.array(dl[k], float)
            s = v[v[:, 0] > 0, 2]
            w.writerow([k[0], k[1], "BA" if k[2] else "AB", k[3], len(v), round(v[:, 0].mean(), 4), round(v[:, 1].mean(), 4), *((round(float(np.quantile(s, q)), 2) for q in (.5, .95)) if len(s) else ("", ""))])


SWEEP = {"default": {}, "1 clean turn": {"up_turns": 1}, "3 clean turns": {"up_turns": 3}, "5 clean turns": {"up_turns": 5}, "no dwell": {"dwell_s": 0.}, "dwell 30 s": {"dwell_s": 30.},
         "stale 20 s": {"stale_s": 20.}, "stale 120 s": {"stale_s": 120.}, "never stale": {"stale_s": 1e9}, "leave HD at 5 %": {"bad": .05}, "leave HD at 20 %": {"bad": .20},
         "clean 0": {"clean": 0.}, "clean 10 %": {"clean": .10, "bad": .10}, "no hysteresis": {"up_turns": 1, "dwell_s": 0., "clean": .10, "bad": .10}}


def sw(a):
    name, seed = a
    c = V.Conversation(name, seed)
    return name, {k: V.score(c, c.run(lambda st, k=k: X.Directional(dataclasses.replace(X.Params(), **SWEEP[k])))) for k in SWEEP}


def sweep(seeds=24):
    S = ("threshold oscillation", "asymmetric, shadowed", "shadowing 6 dB", "burst losses", "interference 7 s in 35 s", "simultaneous changes", "delayed feedback", "missing feedback 50 %", "long silence, then PTT", "one direction dead")
    acc = {}
    with Pool(4) as p:
        for n, o in p.imap_unordered(sw, [(n, 1000 + s) for n in S for s in range(seeds)], chunksize=4):      # not the seeds of `main`
            for k, v in o.items():
                acc.setdefault((n, k), []).append(v)
    with open(HERE / "results" / "controller_sweep.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        q = ("usable", "worst_direction", "words_weighted", "hd_share", "too_high", "too_low", "changes_per_min", "bounces_per_min")
        w.writerow(["scenario", "setting", "conversations", *q])
        for n in S:
            for k in SWEEP:
                w.writerow([n, k, seeds, *(round(float(np.mean([x[y] for x in acc[n, k]])), 4) for y in q)])


def limit(seeds=16):
    acc = {}
    with Pool(4) as p:
        J = [(n, s, x) for x in (.05, .20) for n in scenarios() for s in range(seeds)]
        for a, (n, s, o, _) in zip(J, p.imap(conv, J, chunksize=4)):
            for k, v in o.items():
                acc.setdefault((a[2], n, k), []).append(v)
    with open(HERE / "results" / "usable_limit.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["loss_limit", "scenario", "algorithm", "conversations", "usable", "words_weighted"])
        for k in acc:
            w.writerow([*k, seeds, *(round(float(np.mean([x[y] for x in acc[k]])), 4) for y in ("usable", "words_weighted"))])


if __name__ == "__main__":
    for x in sys.argv[1:] or ("main", "sweep", "limit"):
        t = time.time()
        globals()[x]()
        print(x, round(time.time() - t), "s")
