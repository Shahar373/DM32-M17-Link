#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Every frame format through the radio's own soft modem and framer (SIMULATION). Parts, each about a minute on 4 cores:
  static   noise only, FP3's lock rule and "follow on decodes"            -> results/phy_static.csv
  fading   flat Rayleigh at 1, 4, 10, 40 Hz, also four-frame interleaving -> results/phy_fading.csv
  impair   carrier offset and clock mismatch                              -> results/phy_impair.csv
  modes    recognition, false locks, late entry                           -> results/phy_modes.csv, phy_entry.csv
At one (C/N0, seed) every format meets the same noise and the same fade."""
import csv, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alink  # noqa: E402,F401
from alink import HERE, phy as P  # noqa: E402
from alink.diag import diag_call, diag_decode  # noqa: E402

KEYS = ("std", "hd", "c32k7", "mbe24r3", "mbe24x2", "c16r4", "c16x2")
RULES = {"fp3": (5, 0), "follow": (25, 12)}      # missed syncs that end a lock, bad frames in a row that end a followed call
N = 75


def rngs(seed, c):
    return np.random.default_rng([seed, 1]), np.random.default_rng([seed, int(c * 10), 2])


def gaps(ok):
    """Longest run of frames that did not arrive."""
    best = n = 0
    for x in ok:
        n = 0 if x else n + 1
        best = max(best, n)
    return best


def one(a):
    key, rule, c, seed, kw = a
    data, ch = rngs(seed, c)
    if key.endswith("d4"):
        k = key[:-2]
        s, v, st = diag_call(k, N, 4, data)
        ok = diag_decode(k, 4, P.signal(s, c, ch, **kw), v, st, *RULES[rule])
        return (key, rule, c, *kw.values()), np.array([0, (~ok).sum(), ok.sum(), 0, 0, 0, 0, gaps(ok), 0], float)
    s, info, st = P.call(key, N, data)
    rec, lost = P.run(P.signal(s, c, ch, **kw), [key], *RULES[rule])
    m = P.match(rec, key, 0, info, st)
    u = rec[(rec["open"] > 0)]
    e = u["all_errs"][:, 0]
    return (key, rule, c, *kw.values()), np.array([*np.bincount(m, minlength=4)[:4], e.sum() / P.fmt(key).coded, len(e), lost, gaps(m == 2), (u["sync"] >= 0).sum()], float)


def sweep(jobs, name, extra=()):
    acc = {}
    with Pool(4) as p:
        for k, v in p.imap_unordered(one, jobs, chunksize=8):
            acc.setdefault(k, []).append(v)
    with open(HERE / "results" / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["format", "rule", "cn0_dbhz", *extra, "frames", "no_unit", "rejected", "right", "wrong_accepted", "channel_ber", "calls", "locks_lost", "longest_gap_mean_ms", "sync_seen"])
        for k in sorted(acc, key=lambda k: (k[0], k[1], *k[3:], k[2])):
            v = np.array(acc[k])
            t, n = v.sum(0), v[:, :4].sum()
            w.writerow([*k[:3], *k[3:], int(n), *(round(x / n, 4) for x in t[:4]), round(t[4] / max(t[5], 1), 4), len(v), int(t[6]), round(v[:, 7].mean() * 40), round(t[8] / max(t[5], 1), 4)])
    print(name, "done")


def static(seeds=24):
    sweep([(k, r, c, s, {}) for k in KEYS for r in RULES for c in (41, 42, 43, 43.5, 44, 44.5, 45, 46, 47, 48, 50, 54) for s in range(seeds)], "phy_static")


def fade(seeds=26):
    keys = ("std", "hd", "mbe24r3", "mbe24x2", "c16x2", "mbe24r3d4", "c16x2d4")
    sweep([(k, "follow" if k not in ("std", "hd") else "fp3", c, s, {"doppler": d}) for k in keys for d in (1, 4, 10, 40) for c in (46, 50, 54, 58, 62) for s in range(seeds)],
          "phy_fading", ["doppler_hz"])


def modes(seeds=130):
    """Every robust or HD transmission offered to a receiver that tries all three: which format does it accept?"""
    J = [(k, c, s) for k in TRY for c in (42, 43, 44, 45, 46, 48, 52) for s in range(seeds)]
    J += [(k, c, s) for k in ("noise", "std", "random") for c in (44, 60) for s in range(seeds)]
    acc = {}
    with Pool(4) as p:
        for k, v in p.imap_unordered(mode_job, J, chunksize=8):
            acc[k] = acc.get(k, 0) + v
    with open(HERE / "results" / "phy_modes.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["sent", "cn0_dbhz", "calls", "seconds", *(f"accepted_{k}" for k in TRY), "wrong_format_frames", "calls_with_wrong_format", "calls_two_agree_wrong", "calls_two_agree_right"])
        for k in sorted(acc):
            w.writerow([*k, *(round(float(x), 1) for x in acc[k])])


TRY = ("hd", "mbe24x2", "c16x2")


def mode_job(a):
    key, c, seed = a
    data, ch = rngs(seed + 5000, c)
    if key == "noise":
        x = P.signal(np.zeros(0), -20, ch, tail=3.)
    elif key == "random":
        x = P.signal(data.choice([-3., -1., 1., 3.], 14400), c, ch)
    else:
        x = P.signal(P.call(key, N, data)[0], c, ch)
    rec, _ = P.run(x, TRY, *RULES["follow"])
    ch = rec["chosen"][rec["chosen"] >= 0]
    n = np.bincount(ch, minlength=3)
    me = TRY.index(key) if key in TRY else -1
    wrong = n.sum() - (n[me] if me >= 0 else 0)
    two = [a for a, b in zip(ch, ch[1:]) if a == b]              # the rule proposed: two accepted frames in a row that agree
    return (key, c), np.array([1, x.size / 8000, *n, wrong, wrong > 0, bool(two) and two[0] != me, bool(two) and two[0] == me], float)


def entry(seeds=130):
    """Joining a call in the middle: time to the first right frame, to two of them, and to the ten parts of the identity."""
    J = [(k, c, s) for k in ("std", "hd", "mbe24r3", "c16x2") for c in (43, 44, 45, 46, 48, 52) for s in range(seeds)]
    acc = {}
    with Pool(4) as p:
        for k, v in p.imap_unordered(entry_job, J, chunksize=8):
            acc.setdefault(k, []).append(v)
    with open(HERE / "results" / "phy_entry.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["format", "cn0_dbhz", "calls", *(f"{a}_{b}_ms" for a in ("one", "two", "identity") for b in ("median", "p95")), "share_two_within_1s", "share_identity_within_1s"])
        for k in sorted(acc):
            v = np.array(acc[k])
            q = [round(float(np.quantile(v[:, i], p, method="higher")) * 1000) for i in range(3) for p in (.5, .95)]
            w.writerow([*k, len(v), *("over 3000" if x >= 9000 else x for x in q), round((v[:, 1] <= 1).mean(), 3), round((v[:, 2] <= 1).mean(), 3)])


def entry_job(a):
    key, c, seed = a
    data, ch = rngs(seed + 9000, c)
    s, info, st = P.call(key, N + 10, data, header=False)
    cut = int(data.integers(192, 192 * 9))                       # the receiver starts somewhere in the call
    x = P.signal(s[cut:], c, ch, lead=0.)
    rec, _ = P.run(x, [key], *RULES["fp3" if key in ("std", "hd") else "follow"])
    m = P.match(rec, key, 0, info, st - cut / 4800, lead=0.)
    base = cut / 4800 - st
    good = np.flatnonzero((m == 2) | ((m == 3) if key in ("std", "hd") else False))     # what the receiver itself would accept
    end = lambda i: (i + 1) * .04 - base  # noqa: E731
    parts, when = set(), 9.
    P_ = 10 if key != "std" else 6
    for i in good:
        parts.add(i % P_)
        if len(parts) == P_:
            when = end(i)
            break
    return (key, c), (end(good[0]) if len(good) else 9., end(good[1]) if len(good) > 1 else 9., when)


NEAR = {"std": 46.5, "hd": 46, "c32k7": 45, "mbe24r3": 44, "c16x2": 43}      # each format where a fraction of a dB shows


def impair(seeds=40):
    rule = lambda k: "follow" if k not in ("std", "hd") else "fp3"  # noqa: E731
    J = [(k, rule(k), c, s, {"cfo": float(o), "ppm": float(q)}) for k in NEAR for c in (NEAR[k], 52)
         for o, q in ((0, 0), (-1200, 0), (-600, 0), (600, 0), (1200, 0), (0, -50), (0, 50)) for s in range(seeds if c < 52 else 8)]
    sweep(J, "phy_impair", ["offset_hz", "clock_ppm"])


if __name__ == "__main__":
    for w in sys.argv[1:] or ("static", "fade", "impair"):
        globals()[w]()
