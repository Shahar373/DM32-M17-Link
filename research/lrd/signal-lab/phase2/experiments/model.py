#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""results/*.csv of both phases -> lrdlab/model.json: what the report shows beside a recording, always marked as simulation. Every number below comes from a file or names its source."""
import csv
import json
import math
from pathlib import Path

import numpy as np

P2 = Path(__file__).resolve().parents[1]
P1 = P2.parent


def read(p):
    def num(v):
        try:
            v = float(v)
            return None if math.isnan(v) else v
        except ValueError:
            return v or None
    return [{k: num(v) for k, v in r.items()} for r in csv.DictReader(open(p, encoding="utf-8"))]


def at90(x, y):
    """Where a falling error curve passes 10 %"""
    i = next(i for i in range(len(y) - 1) if y[i] > .1 >= y[i + 1])
    return round(x[i] + (y[i] - .1) / (y[i] - y[i + 1]) * (x[i + 1] - x[i]), 1)


r1 = lambda v: None if v is None else round(v, 1)          # noqa: E731
T = (15, 30, 60, 120)
rec, conv, imp = (read(P2 / f"results/phase_{n}.csv") for n in ("receivers", "converge", "impair"))
m = {"receivers": dict(names=[f"{t} ms" for t in T], note=["סימולציה, ליד הסף. ממוצע רגיל של דגימות התדר נכשל כאן לגמרי (75% שגיאות), ולכן אין לו עמודה", "Simulation, near the threshold. Plain averaging of the frequency samples fails here altogether (75 % errors), so it has no bar"], series=[
    dict(name=[he, en], y=[r1(next(r[k] for r in rec if r["tone_ms"] == t)) for t in T]) for he, en, k in (("פאזה משוחזרת (LRD-M ב-DM32)", "rebuilt phase (LRD-M in the DM32)", "loss_db_rebuilt"), ("מגביל אידאלי", "ideal limiter", "loss_db_limited"), ("IQ (SDR)", "IQ (SDR)", "loss_db_iq"))])}

S = {}
for r in conv:
    a, b = r["case"].split(", simulated at ")
    S.setdefault((a, r["tone_ms"]), []).append((float(b.split()[0]), r["loss_against_iq_db"]))
m["converge"] = dict(note=["צלילים של 60ms. גלאי שנעצר מעל תדר מסוים מאבד חלק מכל קליק; סימולציה גסה מדי מסתירה את זה", "60 ms tones. A detector that stops at some frequency loses part of every click; too coarse a simulation hides it"],
                     series=[dict(name=[he, en], x=[a for a, _ in sorted(S[k, 60.])], y=[b for _, b in sorted(S[k, 60.])]) for k, he, en in (("stops at never", "לא נעצר", "never stops"), ("stops at 300 kHz", "נעצר ב-300 קילוהרץ", "stops at 300 kHz"), ("stops at 100 kHz", "נעצר ב-100 קילוהרץ", "stops at 100 kHz"), ("stops at 50 kHz", "נעצר ב-50 קילוהרץ", "stops at 50 kHz")) if (k, 60.) in S])

fp = read(P1 / "results/fp31_curves.csv")
curve = lambda n: at90(*zip(*[(r["cn0_dbhz"], r["fer"]) for r in fp if r["frame"] == n]))          # noqa: E731
st, pt = ({r["plan"]: r for r in read(P2 / f"results/compare_{n}.csv")} for n in ("steady", "parts"))
C = [dict(short="FP3.1", name=["FP3.1 היום (4FSK), ניסיון אחד", "FP3.1 today (4FSK), one try"], found=curve("header_x2"), frame=curve("mcs1"), full=45.4, airtime=.88)]          # full: phase 1, RESULTS.md
for k, s, he, en in (("s1-80", "S1 80/s", "S1‏: 80 סימבולים בשנייה, D=300, כפי ששורטט", "S1: 80 symbols/s, D = 300, as sketched"), ("s1-50", "S1 50/s", "S1‏: 50 סימבולים בשנייה, כפי ששורטט", "S1: 50 symbols/s, as sketched"), ("s1-80 long", "80/s, 30 s", "אפנון S1 80/s במסגרת של S2, הודעה ארוכה", "S1's 80/s in S2's long frame"),
                     ("s1-50 long", "50/s, 30 s", "אפנון S1 50/s במסגרת של S2, הודעה ארוכה", "S1's 50/s in S2's long frame"), ("lrdm-30", "LRD-M 30", "LRD-M‏, 30ms", "LRD-M, 30 ms"), ("lrdm-60", "LRD-M 60", "LRD-M‏, 60ms", "LRD-M, 60 ms"), ("lrdl", "LRD-L", "LRD-L", "LRD-L")):
    C.append(dict(short=s, name=[he, en], found=r1(pt[k]["found_90_dbhz"]), frame=r1(pt[k]["decoded_when_given_90_dbhz"]), full=r1(st[k]["confirmed_90_dbhz"]), airtime=round(pt[k]["burst_s"], 2)))
m["candidates"] = dict(rows=C)

D, L = read(P2 / "results/deadline_text.csv"), read(P2 / "results/deadline_linear.csv")
m["deadline"] = dict(series=[dict(name=[f"LRD-M {t}ms", f"LRD-M {t} ms"], x=[r["deadline_s"] for r in D if r["tones"] == t], y=[r1(r["confirmed_90_dbhz"]) for r in D if r["tones"] == t]) for t in (60, 30, 20, 15)] + [dict(name=["LRD-L"] * 2, x=[r["deadline_s"] for r in L if r["information_bits"] == 448], y=[r1(r["confirmed_90_dbhz"]) for r in L if r["information_bits"] == 448])])

I = {(r["case"], r["tone_ms"]): r["loss_against_iq_db"] for r in imp}
own = {t: I["nothing", t] for t in T}
extra = lambda c, t: max(0., round(I[c, t] - own[t], 1))          # noqa: E731
hp = (("0.03", .03), ("0.1", .1), ("0.3", .3), ("1", 1.))
m["corner"] = dict(series=[dict(name=[f"{t}ms", f"{t} ms"], x=[b for _, b in hp], y=[extra(f"high-pass {a} Hz", t) for a, _ in hp]) for t in (30, 60)])
W = [r for r in read(P2 / "results/carrier_level.csv")]
m["stop"] = dict(series=[dict(name=[he, en], x=[r["cn0_dbhz"] for r in W if r["fault"] == k and r["deficit_db"] is not None], y=[round(r["deficit_db"], 2) for r in W if r["fault"] == k and r["deficit_db"] is not None]) for k, he, en in (("intact", "תקין", "intact"), ("stops at 100 kHz", "נעצר ב-100 קילוהרץ", "stops at 100 kHz"))])

fine = lambda k, t: r1(max(S[k, t])[1] - max(S["stops at never", t])[1])          # noqa: E731
row = lambda he, en, a, b, c, hh, he2: dict(name=[he, en], m30=a, m60=b, l=c, how=[hh, he2])          # noqa: E731
q = lambda c: [f"+{extra(c, t)} dB" for t in (30, 60)]          # noqa: E731
A7 = ["נושא יציב וחלש, 20 עד 42dB-Hz‏ (A7)", "a weak steady carrier, 20 to 42 dB-Hz (A7)"]
NO = ["20 הקלטות רעש של 5 שניות, או אחת של 60‏ (A4)", "20 noise captures of 5 s, or one of 60 s (A4)"]
m["unknowns"] = [
    row("הגלאי נעצר ב-300± קילוהרץ", "the detector stops at ±300 kHz", f"+{fine('stops at 300 kHz', 30.)} dB", f"+{fine('stops at 300 kHz', 60.)} dB", "0", *A7),
    row("הגלאי נעצר ב-100± קילוהרץ", "the detector stops at ±100 kHz", f"+{fine('stops at 100 kHz', 30.)} dB", f"+{fine('stops at 100 kHz', 60.)} dB", "0", *A7),
    row("קבל או AFC, ברך 0.1 הרץ, לא מתוקן", "capacitor or AFC, corner 0.1 Hz, not undone", *q("high-pass 0.1 Hz"), "0", *NO),
    row("קבל או AFC, ברך 1 הרץ, לא מתוקן", "capacitor or AFC, corner 1 Hz, not undone", *q("high-pass 1 Hz"), "0", *NO),
    row("קנה המידה שגוי ב-2%", "gain wrong by 2 %", *q("gain +2 %"), "0", "נושא יציב: הסריקה מוצאת אותו", "a steady carrier: the scan finds it"),
    row("קנה המידה שגוי ב-5%", "gain wrong by 5 %", *q("gain +5 %"), "0", "נושא יציב: הסריקה מוצאת אותו", "a steady carrier: the scan finds it"),
    row("הדגימות נחתכות ב-2.8 קילוהרץ", "samples clip at 2.8 kHz", *q("samples clip at 2.8 kHz"), "0", "כל הקלטת רעש", "any noise capture"),
    row("רעש נוסף אחרי הגלאי, 60 הרץ rms", "extra noise after the detector, 60 Hz rms", *q("60 Hz rms after the detector"), "-", *A7),
    row("הפרש שעונים 30ppm", "clocks 30 ppm apart", "-", "-", "נכשל · fails", "הקלטה זוגית עם SDR", "a paired recording with an SDR")]
N = lambda a, b, c, d, e, f: dict(what=[a, b], tells=[c, d], needs=[e, f])          # noqa: E731
m["next"] = [
    N("רעש בלבד: 20 הקלטות שקטות של 5 שניות (A3, A4)", "Noise only: 20 quiet captures of 5 s (A3, A4)", "חיתוך של הדגימות, מסנן השמע, קבל או AFC מברך של 0.1 עד 0.3 הרץ ומעלה", "Clipping, audio filter, a capacitor or AFC from a corner of 0.1 to 0.3 Hz up", "מכשיר אחד, הכבל, קושחת המעבדה של S1", "One radio, its cable, S1's laboratory image"),
    N("אותו דבר עם AFC כבוי (A5)", "The same with AFC off (A5)", "אם שקע נעלם, המקור הוא ה-AFC", "If a notch goes away it was the AFC", "אותו ציוד", "The same"),
    N("נושא יציב וחלש, 5 שניות ומעלה, 20 עד 42dB-Hz‏ (A7)", "A weak steady carrier, 5 s or more, 20 to 42 dB-Hz (A7)", "האם הפאזה נשמרת: ההכרעה בין LRD-M ל-LRD-L, וגם קנה המידה", "Whether the phase survives: LRD-M or LRD-L, and the gain as well", "אותו ציוד ונושא שכבר קיים באוויר. ה-RSP1B על אנטנה משלו בודק שהוא יציב", "The same and a carrier that is already on the air; the RSP1B on its own antenna checks that it is steady"),
    N("הקלטה זוגית של אות חלש קיים", "A paired recording of a weak signal that is there anyway", "אותה הכרעה גם כשהאות מאופנן, וגם הפרש השעונים", "The same decision for a modulated signal, and the clock difference", "DM32 ו-RSP1B, שתי אנטנות נפרדות", "DM32 and RSP1B on two antennas"),
    N("רגישות ב-dBm, השוואת LRD-M מול IQ על אותו אות", "Sensitivity in dBm, LRD-M against IQ on one signal", "כמה טווח באמת", "How much range in truth", "מחולל מכויל, מנחתים, עומס דמה, מפצל", "Calibrated generator, attenuators, load, splitter")]
m["source"] = "phase 1 results/fp31_curves.csv, RESULTS.md; phase 2 results/phase_*.csv, carrier_level.csv, compare_*.csv, deadline_*.csv. SIMULATION"
clean = json.loads(json.dumps(m, ensure_ascii=False, default=float), parse_constant=lambda _: None)
(P2 / "lrdlab/model.json").write_text(json.dumps(clean, ensure_ascii=False, indent=1) + "\n", "utf-8")
print("lrdlab/model.json", len(json.dumps(clean)), "bytes")
for c in C:
    print(c["short"], c["found"], c["frame"], c["full"], c["airtime"])
for u in m["unknowns"]:
    print(u["name"][1], u["m30"], u["m60"], u["l"])
assert np.isfinite(C[0]["frame"])
