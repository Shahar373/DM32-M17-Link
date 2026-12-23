#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What overlay 1703 costs far off frequency, why, and whether another rule at the end of the lock would be better. HOST, SYNTHETIC, no radio.

    firmware/scripts/build_profiles.sh --prepare
    python tools/modem/offset_study.py                        # one or two minutes
    python tools/modem/offset_study.py --full --out DIR        # docs/fp3/MODEM_OFFSET_1000HZ.md has the seeds it used
    python tools/modem/offset_study.py --full --part offsets   # one part: offsets, causes, rules

Every version is a private copy of the prepared tree's air_softmodem.c, and all get the same samples (softmodem_sweep.c).
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import pathlib
import random
import subprocess
import tempfile
from multiprocessing.pool import ThreadPool

import sweep

FRAMES = 25
SETUP = 1                   # m17_rx.h M17_SYNC_ID_LSF
END = "static void unlock(air_softmodem_t *m)\n{\n\tm->locked = false;\n\tm->off = 0;\n"
RELOCK = "\tm->since_sync = 0;\n\tm->locked = true;\n"


def swap(*pairs):
    def f(text: str) -> str:
        for a, b in pairs:
            assert text.count(a) == 1, a
            text = text.replace(a, b)
        return text
    return f


def at_unlock(code: str):
    return (END, END.replace("\tm->off = 0;\n", code))


# What else could happen to the offset when the lock ends. "before" is the tree without overlay 1703
RULES = {
    "after": swap(),
    "keep to 1.5 levels": swap(at_unlock("\tif (m->off > OFF_MAX || m->off < -OFF_MAX)\n\t\tm->off = 0;\n")),
    "keep to 0.75 level": swap(at_unlock("\tif (m->off > OFF_MAX / 2 || m->off < -OFF_MAX / 2)\n\t\tm->off = 0;\n")),
    "halve": swap(at_unlock("\tm->off = m->off > OFF_MAX || m->off < -OFF_MAX ? 0 : m->off / 2;\n")),
    # the average takes the offset over (line units -> input counts), and forgets it at its own pace
    "into the average": swap(at_unlock("\tif (m->off <= OFF_MAX * 5 / 3 && m->off >= -OFF_MAX * 5 / 3)\n"
                                       "\t\tm->dc += (int32_t)((int64_t)m->off * 256 * 1024 / ((int64_t)m->gain * m->box));\n\tm->off = 0;\n")),
    # only an offset three syncs in a row stood behind comes back, also after a later chance sync
    "last real signal's": swap(("static void unlock(", "static int16_t real_off;\nstatic unsigned real_n;\nstatic void unlock("),
                               at_unlock("\tif (real_n >= 2)\n\t\treal_off = m->off;\n\treal_n = 0;\n\tm->off = real_off;\n"),
                               (RELOCK, "\treal_n = m->locked ? real_n + 1 : 0;\n" + RELOCK)),
}
STEP = "\t\t\t\tunlock(m);\n\t\t\t\tm->gain ="
TIMEOUT = "\t\t\tunlock(m);\t// the syncs stopped coming\n"
LIMIT = "\tif (a > LVL_MAX || b > OFF_MAX || b < -OFF_MAX)\n"
WIDE = (LIMIT, LIMIT.replace("OFF_MAX", "OFF_MAX * 5 / 3"))
WIDE_LOCKED = (("SM_HOT static bool fit_pattern(", "static int32_t off_max = OFF_MAX;\nSM_HOT static bool fit_pattern("),
               (LIMIT, LIMIT.replace("OFF_MAX", "off_max")),
               ("\tuint16_t best = Q_NONE;\n", "\tuint16_t best = Q_NONE;\n\n\toff_max = m->locked ? OFF_MAX * 5 / 3 : OFF_MAX;\n"))
# Not about the end of the lock at all: a sync found while locked may be 2.5 levels off instead of 1.5
RULES["in-call syncs to 2.5 levels"] = swap(*WIDE_LOCKED)
# Overlay 1703 at one of its two places only, and the limit that ends the lock inside a call moved
CAUSES = {
    "after": swap(),
    "cleared only when the syncs stop": swap((STEP, STEP.replace("unlock(m)", "m->locked = false"))),
    "cleared only at a level step": swap((TIMEOUT, TIMEOUT.replace("unlock(m)", "m->locked = false"))),
    # the syncs of a call that is more than 1.5 levels off its frozen average: accepted
    "fit takes 2.5 levels": swap(WIDE),
    "fit takes 2.5 levels, locked": swap(*WIDE_LOCKED),
}


def build(work: pathlib.Path, rules: dict) -> dict[str, pathlib.Path]:
    exe = sweep.build(work)
    text = (work / "after.c").read_text()
    for i, (name, f) in enumerate(rules.items()):
        if name != "after":
            c = work / f"rule{i}.c"
            c.write_text(f(text))
            exe[name] = sweep.compile_(c, work / f"rule{i}")
    return exe


def run(exe, cases, versions, seeds, jobs, n):
    """cases: (sweep.GROUPS' case, extra flags) -> for each case and version the streams, one a seed: (summary, transmissions)"""
    def one(r):
        (c, x), s = r
        res = []
        with tempfile.NamedTemporaryFile() as f:       # the first version's run computes the samples, the others read them
            for i, v in enumerate(versions):
                out = subprocess.run([str(exe[v]), *map(str, c), str(n), str(s), "-t", *x, "-r" if i else "-w", f.name], capture_output=True, text=True,
                                     check=True).stdout.splitlines()
                res.append((json.loads(out[-1]), [json.loads(q) for q in out[:-1]]))
        return res

    with ThreadPool(jobs) as pool:
        got = iter(pool.map(one, [(c, s) for c in cases for s in seeds], chunksize=1))
    for case in cases:
        streams = [next(got) for _ in seeds]
        yield case, {v: [q[i] for q in streams] for i, v in enumerate(versions)}


def bits(x: int) -> int:
    return bin(x).count("1")


def interval(d: list[int], n: int = 2000) -> list[int]:
    """95 % of the sum of d, by resampling whole streams (the losses of a call come together)."""
    g = random.Random(1)
    t = sorted(sum(g.choices(d, k=len(d))) for _ in range(n))
    return [t[int(.025 * n)], t[int(.975 * n) - 1]]


def sign_test(a: int, b: int) -> float:
    """Two-sided exact McNemar: a against b calls hit in one version only."""
    n, k = a + b, min(a, b)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


ALL = (1 << FRAMES) - 1


def missing(t):
    return ALL & ~(t[0] | t[1])


def voice(res: dict[str, list], ref: str = "before") -> dict:
    """res: version -> a list of streams, each a list of calls, the same samples in every version."""
    out = {}
    for v, streams in res.items():
        calls = [t for s in streams for t in s]
        hist = [sum(missing(t) >> i & 1 for t in calls) for i in range(FRAMES)]
        wrong = [sum(t[1] >> i & 1 for t in calls) for i in range(FRAMES)]
        bad = [t for t in calls if missing(t) or t[1]]
        o = out[v] = {"calls": len(calls), "frames": len(calls) * FRAMES, "missing": sum(hist), "wrong": sum(bits(t[1]) for t in calls),
                      "calls_hit": len(bad), "calls_lost": sum(not t[0] and not t[1] for t in calls),
                      "missing_by_frame": hist, "wrong_by_frame": wrong,
                      "setup_sync_missed": sum(not (t[6] == SETUP and t[5]) for t in calls),
                      "hit_and_setup_sync_missed": sum(not (t[6] == SETUP and t[5]) for t in bad),
                      "lock_ran_out": sum(t[10] > 0 for t in calls), "hit_and_lock_ran_out": sum(t[10] > 0 for t in bad),
                      "hit_and_locked_before": sum(t[2] for t in bad), "locked_before": sum(t[2] for t in calls)}
        if v != ref:
            r = [t for s in res[ref] for t in s]
            worse = sum(bits(missing(t)) + bits(t[1]) > bits(missing(q)) + bits(q[1]) for t, q in zip(calls, r))
            better = sum(bits(missing(t)) + bits(t[1]) < bits(missing(q)) + bits(q[1]) for t, q in zip(calls, r))
            per = [(sum(bits(missing(t)) - bits(missing(q)) for t, q in zip(a, b)), sum(bits(t[1]) - bits(q[1]) for t, q in zip(a, b)))
                   for a, b in zip(streams, res[ref])]
            o["against"] = {"version": ref, "calls_worse": worse, "calls_better": better, "p": float(f"{sign_test(worse, better):.2g}"),
                            "missing_diff": sum(p[0] for p in per), "missing_diff_95": interval([p[0] for p in per]),
                            "wrong_diff": sum(p[1] for p in per), "wrong_diff_95": interval([p[1] for p in per])}
    return out


def kept(streams, cfo):
    """Before the fix: how a call fared by what the modem held when it began."""
    out = {}
    for name, test in (("within 300 Hz of the call's", lambda t: abs(t[3] - cfo) <= 300), ("anything else", lambda t: abs(t[3] - cfo) > 300)):
        k = [t for s in streams for t in s if test(t)]
        out[name] = {"calls": len(k), "calls_hit": sum(bool(missing(t) or t[1]) for t in k), "setup_sync_missed": sum(t[6] != SETUP or not t[5] for t in k)}
    return out


def part_offsets(work, full, seed0, jobs, count):
    exe = build(work, {})
    offs = (300, 600, 700, 800, 900, 1000, 1100, 1200) if full else (1000, 1200)
    seeds = range(seed0, seed0 + (count or (40 if full else 2)))
    cases = [(("voice", c, s * f, 1500, "noise"), x) for x in ((), ("-a",)) for c in ((48, 52, 60) if full else (52,)) for f in offs for s in (1, -1)
             if not x or (s > 0 and c == 52)]
    rows = []
    for (c, x), res in run(exe, cases, ("before", "after"), seeds, jobs, 25):
        res = {v: [q[1] for q in r] for v, r in res.items()}
        rows.append({"cn0": c[1], "cfo": c[2], "alternating": bool(x), **voice(res), **({} if x else {"kept_offset": kept(res["before"], c[2])})})
    print("| C/N0 | Off, Hz | Calls | Missing before | after | Wrong before | after | Calls worse / better | p | Lock ran out before | after |")
    print("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        b, a = r["before"], r["after"]
        print(f"| {r['cn0']} | {'±' if r['alternating'] else ''}{r['cfo']} | {b['calls']} | {b['missing']} | {a['missing']} | {b['wrong']} | {a['wrong']} | "
              f"{a['against']['calls_worse']} / {a['against']['calls_better']} | {a['against']['p']} | {b['lock_ran_out']} | {a['lock_ran_out']} |")
    return {"seeds": [seeds[0], seeds[-1]], "cases": rows}


def part_causes(work, full, seed0, jobs, count):
    exe = build(work, CAUSES)
    seeds = range(seed0, seed0 + (count or (40 if full else 2)))
    cases = [(("voice", c, f, 1500, "noise"), ()) for c in ((52, 60) if full else (60,)) for f in ((-1200, -1000, 1000, 1200) if full else (-1200, 1200))]
    rows = []
    for (c, _), res in run(exe, cases, ("before", *CAUSES), seeds, jobs, 25):
        res = {v: [q[1] for q in r] for v, r in res.items()}
        rows.append({"cn0": c[1], "cfo": c[2], **voice(res, "after")})
        for v in res:
            q = rows[-1][v]
            print(f"{c[1]} dB-Hz, {c[2]:+} Hz, {v}: missing {q['missing']}, wrong {q['wrong']}, calls hit {q['calls_hit']}, lock ran out in "
                  f"{q['lock_ran_out']} of {q['calls']}, {q['hit_and_lock_ran_out']} of them hit", flush=True)
    return {"seeds": [seeds[0], seeds[-1]], "cases": rows}


def part_rules(work, full, seed0, jobs, count):
    exe = build(work, RULES)
    versions = ["before", *RULES]
    seeds = range(seed0, seed0 + (count or (40 if full else 1)))
    groups = {g: ([(c, ()) for c in cases], n) for g, (cases, n) in sweep.GROUPS.items()}
    groups["packets, offset changes sign"] = ([(("packet", 52, f, 1500, "noise"), ("-a",)) for f in (300, 600, 1000)], 50)
    groups["voice, offset changes sign"] = ([(("voice", 52, f, 1500, "noise"), ("-a",)) for f in (300, 600, 1000)], 25)
    groups["voice, 800 to 1200 Hz off"] = ([(("voice", 52, s * f, 1500, "noise"), ()) for f in (800, 1000, 1200) for s in (1, -1)], 25)
    if not full:
        groups = {g: (c[::3], n) for g, (c, n) in groups.items() if "gone" not in g and "weak" not in g}
    table = {}
    for g, (cases, n) in groups.items():
        res = {v: [] for v in versions}
        for _, q in run(exe, cases, versions, seeds, jobs, n):
            for v in versions:
                res[v] += q[v]
        table[g] = {}
        for v in versions:
            t = sum((collections.Counter({k: x for k, x in q[0].items() if k not in sweep.KEYS}) for q in res[v]), collections.Counter())
            o = table[g][v] = {k: round(t[k], 1) for k in ("sent", "lost", "frames_sent", "right", "wrong", "false", "locks", "seconds", "wild_seconds")}
            d = [a[0]["right"] - b[0]["right"] for a, b in zip(res[v], res["after"])]
            lost = [a[0]["lost"] - b[0]["lost"] for a, b in zip(res[v], res["after"])]
            o["against_after"] = {"right": sum(d), "right_95": interval(d), "lost": sum(lost), "lost_95": interval(lost)}
            print(f"{g} | {v} | lost {o['lost']} of {o['sent']} | right {o['right']} ({sum(d):+}, {o['against_after']['right_95']}) of {o['frames_sent']} | "
                  f"wrong {o['wrong']} | false {o['false']} | chance syncs {o['locks'] if 'signal' in g else '-'}", flush=True)
    return {"seeds": [seeds[0], seeds[-1]], "groups": table}


PARTS = {"offsets": part_offsets, "causes": part_causes, "rules": part_rules}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--part", choices=PARTS, action="append")
    ap.add_argument("--first-seed", type=int, default=7000)
    ap.add_argument("--seeds", type=int, help="streams a case (default 40 with --full, else 1 or 2)")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--out", type=pathlib.Path, help="a directory: modem_offset_<part>.json")
    a = ap.parse_args()
    for name in a.part or PARTS:
        print(f"\n{name}", flush=True)
        with tempfile.TemporaryDirectory() as d:
            res = PARTS[name](pathlib.Path(d), a.full, a.first_seed, a.jobs, a.seeds)
        if a.out:
            a.out.mkdir(parents=True, exist_ok=True)
            (a.out / f"modem_offset_{name}.json").write_text(json.dumps({"label": "HOST, SYNTHETIC", **res}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
