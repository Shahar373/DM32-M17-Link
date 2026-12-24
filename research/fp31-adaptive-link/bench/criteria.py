#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Acceptance criteria AR-1 ... AR-11 against the committed results, and what a codec's quality must be worth for adaptation to pay.
-> results/acceptance.csv, codec_value.csv (reads only CSV files; no simulation)"""
import csv, sys
from pathlib import Path
import numpy as np
R = Path(__file__).resolve().parents[1] / "results"
FIXED = ("fixed HD", "fixed Standard", "fixed strong-code 3200", "fixed long range", "fixed Codec2 1600")
CAND = ("A symmetric", "B directional", "C hybrid", "B, three modes")
ASYM_FADE = ("asymmetric 6 dB", "asymmetric, shadowed", "shadowing 6 dB", "slow fading 1 Hz", "fast fading 10 Hz")
STEADY = ("strong static", "weak static", "very weak static", "threshold oscillation")


def read(n):
    with open(R / n) as f:
        return list(csv.DictReader(f))


def table():
    return {(r["scenario"], r["algorithm"]): r for r in read("system.csv")}


def judge():
    S = table()
    names = list(dict.fromkeys(k[0] for k in S))
    v = lambda n, a, q: float(S[n, a][q])  # noqa: E731
    out = []
    for a in CAND:
        for metric, words in (("usable", "usable share"), ("words_weighted", "weighted by machine word accuracy")):
            for base, fixed in (("every fixed mode", FIXED), ("fixed modes without Codec2 1600", FIXED[:-1])):
                rel = {n: v(n, a, metric) / max(v(n, f, metric) for f in fixed) - 1 for n in names if max(v(n, f, metric) for f in fixed) > .01}
                w = min(rel, key=rel.get)
                out.append(["AR-2", a, words, base, f"{rel[w]:+.1%} in '{w}'; {sum(x < -.05 for x in rel.values())} of {len(rel)} below -5 %", "pass" if rel[w] >= -.05 else "FAIL"])
                good = [n for n in ASYM_FADE if rel.get(n, 0) >= .10]
                out.append(["AR-3", a, words, base, f"{len(good)} of {len(ASYM_FADE)} at +10 % or more: {', '.join(good) or 'none'}", "pass" if len(good) >= 2 else "FAIL"])
        q = {n: v(n, a, "changes_per_min") for n in STEADY}
        out.append(["AR-8", a, "mode changes a minute", "", f"most in steady and threshold scenarios {max(q.values()):.2f}, anywhere {max(v(n, a, 'changes_per_min') for n in names):.2f}", "pass" if max(q.values()) <= 6 else "FAIL"])
        up, dn = v("simultaneous changes", a, "recovery_up_s"), v("simultaneous changes", a, "recovery_down_s")
        out.append(["AR-7", a, "mean time to the right mode", "", f"down {dn:.0f} s, up {up:.0f} s, up after total loss {v('complete loss and recovery', a, 'recovery_up_s'):.0f} s (60 = not before the next step)", "pass" if max(up, dn) <= 10 else "FAIL"])
        ctl = "fixed Codec2 1600" if a == "B, three modes" else "fixed long range"
        same = v("missing feedback 100 %", a, "usable") == v("missing feedback 100 %", ctl, "usable") and v("missing feedback 100 %", a, "hd_share") == 0
        out.append(["AR-6", a, "no report ever arrives", "", "stays in the control mode, as the fixed mode does" if same else "leaves the control mode", "pass" if same else "FAIL"])
    rec = {(r["sent"], r["rule"]): r for r in read("recognition.csv")}
    x, y = rec["all voice modes", "2 agree + place"], rec["std", "2 agree + place"]
    out.append(["AR-4", "receiver", "wrong mode, late entry, two frames that agree on format and place", "", f"{x['decided_wrong']} of {x['transmissions']} (95 % bound {x['wrong_share_upper95']}); standard M17 traffic {y['decided_wrong']} of {y['transmissions']}", "pass" if float(x["wrong_share_upper95"]) <= 1e-4 else "FAIL"])
    e = {(r["format"], float(r["cn0_dbhz"])): r for r in read("phy_entry.csv")}
    out.append(["AR-5", "receiver", "speech within 1 s of joining", "", "; ".join(f"{k} at {c} dB-Hz {float(e[k, c]['share_two_within_1s']):.0%}" for k, c in (("hd", 46.), ("mbe24r3", 45.), ("c16x2", 43.))), "pass" if min(float(e[k, c]["share_two_within_1s"]) for k, c in (("hd", 46.), ("mbe24r3", 45.), ("c16x2", 43.))) >= .95 else "FAIL"])
    out.append(["AR-9", "resources", "", "", "see docs/RESOURCES.md: no DM32 time measured", "open"])
    out.append(["AR-10", "data", "robust frames where voice has gone", "", "see delivery.csv", "simulated only"])
    out.append(["AR-11", "controller", "", "", "the interface has no key-up, power, frequency or bandwidth call", "pass by design"])
    with open(R / "acceptance.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["criterion", "candidate", "measure", "against", "result", "verdict"])
        w.writerows(sorted(out, key=lambda r: (int(r[0][3:]), r[1])))


def value():
    """B two-mode, with a second of long-range speech worth w seconds of HD speech."""
    S, rows = table(), []
    names = [n for n in dict.fromkeys(k[0] for k in S) if n != "one FP3 peer"]
    k = 1 - (1 - .690) / (1 - .531)                                 # words_weighted = usable - k x (usable in LR)
    for w in np.arange(.3, 1.001, .05):
        rel = []
        for n in names:
            b = S[n, "B directional"]
            lr = (float(b["usable"]) - float(b["words_weighted"])) / k
            mine = float(b["usable"]) - (1 - w) * lr
            best = max(float(S[n, "fixed HD"]["usable"]), w * float(S[n, "fixed long range"]["usable"]))
            if best > .01:
                rel.append(mine / best - 1)
        rel = np.array(rel)
        rows.append([round(float(w), 2), round(float(rel.mean()), 4), round(float(rel.min()), 4), round(float(rel.max()), 4), int((rel >= .10).sum()), int((rel < -.05).sum()), len(rel)])
    with open(R / "codec_value.csv", "w", newline="") as f:
        z = csv.writer(f, lineterminator="\n")
        z.writerow(["value_of_long_range_speech", "mean_difference", "worst", "best", "scenarios_10pct_better", "scenarios_5pct_worse", "scenarios"])
        z.writerows(rows)


def tables():
    """results/TABLES.md, for reading."""
    S = table()
    names = list(dict.fromkeys(k[0] for k in S))
    A = (*FIXED, *CAND, "own signal only", "oracle (raw)")
    o = ["<!-- SPDX-License-Identifier: MIT; written by bench/criteria.py -->", "# Result tables", "",
         "SIMULATION. 40 conversations of 10 minutes a scenario; every column met the same channels, turns and random numbers. Not measured intelligibility."]
    for q, t in (("usable", "Talk time with usable frames, mean of both directions, %"), ("worst_direction", "The worse direction, %"), ("both_ways", "A turn and its answer both usable, %"),
                 ("words_weighted", "Usable time weighted by the codec's machine word accuracy (HD = 100), %")):
        o += ["", f"## {t}", "", "| Scenario | " + " | ".join(A) + " |", "|---" * (len(A) + 1) + "|"]
        o += ["| " + " | ".join([n, *(f"{100 * float(S[n, a][q]):.1f}" if (n, a) in S else "" for a in A)]) + " |" for n in names]
    o += ["", "## Architecture B in detail", "", "| Scenario | frames lost % | longest gap s | late opening s | turns unheard % | changes/min | bounces/min | HD too often % | HD too seldom % |", "|---" * 9 + "|"]
    for n in names:
        r = S[n, "B directional"]
        f = lambda q, k=1.: f"{k * float(r[q]):.2f}"  # noqa: E731, B023
        o.append("| " + " | ".join([n, f"{100 - 100 * float(r['frames_right']):.1f}", f("longest_gap_s"), f("late_open_s"), f("turns_unheard", 100), f("changes_per_min"), f("bounces_per_min"), f("too_high", 100), f("too_low", 100)]) + " |")
    D = read("delivery.csv")
    o += ["", "## Text (80 bytes) and position (22 bytes): delivered / confirmed, %", "", "Four tries. FP3: 18-byte frames, one copy a try. Robust: 7-byte frames, four copies a try, soft values kept.", "",
          "| Scenario | way | text FP3 | text robust | position FP3 | position robust |", "|---|---|---|---|---|---|"]
    d = {(r["scenario"], r["direction"], r["kind"], r["how"]): f"{100 * float(r['delivered']):.0f} / {100 * float(r['confirmed']):.0f}" for r in D}
    o += [f"| {n} | {w} | " + " | ".join(d[n, w, k, h] for k in ("text", "position") for h in ("fp3", "robust")) + " |" for n in names for w in ("AB", "BA")]
    (R / "TABLES.md").write_text("\n".join(o) + "\n")


if __name__ == "__main__":
    judge()
    value()
    tables()
