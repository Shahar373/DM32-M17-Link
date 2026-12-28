#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What does a shorter deadline cost? The whole exchange (burst, blind reception, answer, recognition) planned to end in 20, 25, 27 or 30 s, 448 bits of text (100 Hebrew characters)
or a position. Phase 1's waveform, receiver and assumed overheads. HARDWARE-CONSTRAINED SIMULATION. usage: x6_deadline.py [text | position | linear] -> results/deadline_<part>.csv"""
import sys
import time

import numpy as np

import plans as Q
from base import save, show
from lrd import exchange as E, units as U

RUNS = 80
PARTS = {"text": [(448, ms, d, Q.lrdm(448, ms, d)) for d in (20, 25, 27, 30) for ms in (15, 20, 30, 60)], "position": [(96, ms, d, Q.lrdm(96, ms, d)) for d in (20, 25, 27, 30) for ms in (30, 60)],
         "linear": [(k, "LRD-L", d, Q.lrdl(k, d)) for k in (448, 96) for d in (20, 25, 27, 30)]}


def guess(k, ms, d, p):
    """Where to look: phase 1's 30 s thresholds moved by the energy lost and by the higher code rate."""
    if p.linear:
        return (30.3 if k == 448 else 28.1) + 2 * U.db(E.linear_plan(k).mode.airtime / p.mode.airtime) / 2
    base = {(448, 15): 21.9, (448, 20): 21.3, (448, 30): 20.8, (448, 60): 20.3, (96, 30): 19.8, (96, 60): 16.9}[k, ms]
    q = Q.lrdm(k, ms, 30)
    r, r0 = k / (2 * p.mode.nsym), k / (2 * q.mode.nsym)
    return base + U.db(q.mode.nsym / p.mode.nsym) + 2.5 * max(0, r - max(r0, .5)) / .3


def look(part):
    plan = {(k, ms, d): p for k, ms, d, p in PARTS[part] if p is not None}
    runner = lambda todo: Q.sweep([((key, x), plan[key], E.World(x)) for key, x in todo], RUNS)          # noqa: E731
    r = Q.bracket({key: guess(*key, p) for key, p in plan.items()}, runner, RUNS, (-.8, 0., .8, 1.8), share=lambda v: E.summary(v)["confirmed"])
    return {key: {x: E.summary(v) for x, v in h.items()} for key, h in r.items()}


if __name__ == "__main__":
    for part in sys.argv[1:] or list(PARTS):
        t, rows, have = time.time(), [], look(part)
        for k, ms, d, p in PARTS[part]:
            if p is None:
                rows.append(dict(information_bits=k, tones=ms, deadline_s=d, possible="no: the message does not fit"))
                continue
            h = have[k, ms, d]
            lv = sorted(h)
            a, lo, hi = Q.curve(lv, [h[x]["confirmed"] for x in lv], RUNS)
            rows.append(dict(information_bits=k, tones=ms, deadline_s=d, possible="yes", burst_s=p.mode.airtime, answer_s=p.answer_s, ends_at_s=p.slot_s, confirmed_90_dbhz=a, lo=lo, hi=hi, shares=" ".join(f"{x:g}:{h[x]['confirmed']:.2f}" for x in lv),
                             wrong=sum(h[x]["wrong_accepted"] for x in lv), false_confirms=sum(h[x]["false_confirms"] for x in lv), runs_a_level=RUNS))
        for r in rows:
            ref = [q.get("confirmed_90_dbhz", np.nan) for q in rows if q["information_bits"] == r["information_bits"] and q["deadline_s"] == 30 and q.get("confirmed_90_dbhz") == q.get("confirmed_90_dbhz")]
            if r["possible"] == "yes" and ref:
                r["cost_against_best_30s_db"] = r["confirmed_90_dbhz"] - min(ref)
        save(f"deadline_{part}", rows, t, seeds=f"300000..{300000 + RUNS - 1}")
        show(rows)
