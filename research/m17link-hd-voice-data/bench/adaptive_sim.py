#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The adaptive controller against fixed profiles over changing links (SIMULATION, frame loss from results/data_fer.json).
Output: results/adaptive.json"""
import json, sys
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from hdlab.adaptive import Controller, Profile, Report  # noqa: E402

FER = {}
for r in json.loads((HERE / "results/data_fer.json").read_text())["rows"]:
    if not r["doppler"]:
        FER.setdefault(r["frame"], {})[r["cn0"]] = r["fer"]


def fer(n, c):
    x = sorted(FER[n])
    return float(np.interp(c, x, [FER[n][k] for k in x]))


def need(n):
    c = np.linspace(42, 54, 1201)
    return float(c[np.argmax([fer(n, x) <= .1 for x in c])])


P = [Profile(0, "MCS 1 (control)", 3600, need("mcs1")), Profile(1, "MCS 2", 5200, need("mcs2")), Profile(2, "MCS 3", 6800, need("mcs3"))]
NAME = ["mcs1", "mcs2", "mcs3"]


def path(kind, t, g):
    """C/N0 against time, seconds; the same for every controller at one seed (g: a table of the slow random part, one value per second)."""
    if kind == "steady strong":
        return 58.
    if kind == "steady weak":
        return 46.3
    if kind == "walking away":
        return 60 - t / 40
    if kind == "threshold +-2 dB":
        return 47.3 + 2 * g[int(t)]
    if kind == "shadowing 6 dB":
        return 51 + 6 * g[int(t)]
    if kind == "interference bursts":
        return 40. if int(t / 7) % 5 == 4 else 56.
    raise ValueError(kind)


def go(kind, ctl, seed, seconds=600, frames=44):
    g, t, bits, tx = np.random.default_rng(seed), 0., 0, 0
    w, x = np.random.default_rng(seed + 10 ** 6).normal(0, np.sqrt(1 - .98 ** 2), seconds + 10), [0.]
    for v in w:                                       # unit variance, correlation time 50 s
        x.append(.98 * x[-1] + v)
    if isinstance(ctl, Controller):
        ctl.capabilities([0, 1, 2], 1)
    prof, changes, silent = -1, 0, 0
    while t < seconds:
        c = path(kind, t, x)
        i = ctl.choose(t) if isinstance(ctl, Controller) else ctl
        changes += prof not in (-1, i)
        prof = i
        air = .15 + frames * .04 + .15 + .15 + .15
        t += air
        tx += 1
        lost = int(g.binomial(frames, fer(NAME[i], c)))
        if g.random() < fer("header_x2", c) or g.random() < fer("header_x2", c):
            silent += 1
            t += .5
            if isinstance(ctl, Controller):
                ctl.no_answer(t)
            continue
        bits += (frames - lost) * [18, 26, 34][i] * 8
        if isinstance(ctl, Controller):
            ctl.report(Report(frames, lost, c + g.normal(0, .7), -100.), t)
    return bits / t, changes / t * 60, silent / tx


if __name__ == "__main__":
    out = []
    print("need", [round(p.need_db, 2) for p in P])
    for k in ("steady strong", "steady weak", "walking away", "threshold +-2 dB", "shadowing 6 dB", "interference bursts"):
        r = {}
        for n, mk in [("fixed MCS 1", lambda: 0), ("fixed MCS 2", lambda: 1), ("fixed MCS 3", lambda: 2), ("adaptive", lambda: Controller(P, [0, 1, 2]))]:
            q = np.array([go(k, mk(), s) for s in range(40)]).mean(0)
            r[n] = {"goodput_bps": round(float(q[0])), "changes_per_min": round(float(q[1]), 2), "unanswered": round(float(q[2]), 3)}
        out.append({"link": k, "result": r})
        print(f"{k:22}", {a: (b["goodput_bps"], b["changes_per_min"], b["unanswered"]) for a, b in r.items()})
    (HERE / "results/adaptive.json").write_text(json.dumps({"label": "SIMULATION", "need_db_hz": [p.need_db for p in P], "rows": out}, indent=1))
