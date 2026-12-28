# SPDX-License-Identifier: MIT
"""Results of one or more recordings -> twelve judgements. docs/DECISION_CRITERIA.md gives the reasons and the tests behind every number here.

Rules that no result can override:
  * a rejected file gives INVALID_CAPTURE and no other judgement rests on it
  * SUPPORTED_BY_MEASUREMENT needs measurement_source "hardware". Synthetic and host-test recordings reach PROMISING at most: they test this software
  * and for whatever a source or the moment can imitate (clicks, phase, AFC, gain, drift) two recordings that agree
  * noise alone can show a fault (notch, clipping), never that the phase is intact
  * LRD-M and LRD-L reach PROMISING at most here: SUPPORTED would need known transmissions decoded at known levels, which no recording of this phase is"""
from __future__ import annotations

import math

from .analyse import strong

SUP, PRO, INC, DEG, NOT, BAD = "SUPPORTED_BY_MEASUREMENT", "PROMISING_REQUIRES_MORE_DATA", "INCONCLUSIVE", "DEGRADED", "INCOMPATIBLE", "INVALID_CAPTURE"
LEAD = {30: 9.5, 60: 10.0, "position": 11.2}                 # dB by which LRD-M beats LRD-L in phase 1's model
WINDOW = (20., 42.)                                          # C/N0 where clicks are frequent enough to be judged and the tone can be followed
NOTCH, HINT = 12., 6.                                        # twice the log likelihood ratio. 24 clean carriers gave 6.0 at most, noise 2
TWICE = ("clicks", "phase", "afc", "gain", "drift")            # a statement about the radio, not about one file, needs two recordings that agree
UNDO = {30: 5., 60: 1.}                                      # corner in Hz up to which phase 1 could undo a KNOWN, steady high-pass
LOSS_HP = {30: ((.03, 2.0), (.1, 4.1), (.3, 6.5), (1., 10.6)), 60: ((.03, 4.4), (.1, 7.3), (.3, 9.5), (1., 13.4))}    # results/phase_impair.csv, less the intact receiver's own loss
NAMES = dict(integrity=("Capture integrity", "שלמות ההקלטה"), response=("Frequency response", "תגובת תדר"), clicks=("Click preservation", "שימור הקליקים"), range=("Dynamic range", "טווח דינמי"), gain=("Gain accuracy", "דיוק ההגבר"),
             afc=("AFC and high-pass", "‏AFC וסינון תדרים נמוכים"), phase=("Phase reconstruction", "שחזור הפאזה"), drift=("Drift", "סחיפת תדר"), loss=("Processing loss against IQ", "הפסד מול IQ"), lrdm30=("LRD-M, 30 ms", "‏LRD-M ‏30ms"), lrdm60=("LRD-M, 60 ms", "‏LRD-M ‏60ms"), lrdl=("LRD-L", "‏LRD-L"))
WORSE = [NOT, DEG]


def hp_loss(ms, corner):
    t = [(math.log(a), b) for a, b in LOSS_HP[ms]]
    x = math.log(max(corner, 1e-3))
    if x <= t[0][0]:
        return max(0., t[0][1] * corner / LOSS_HP[ms][0][0])
    for (a, u), (b, v) in zip(t, t[1:]):
        if x <= b:
            return u + (v - u) * (x - a) / (b - a)
    return t[-1][1]


def extra(ms, deficit):
    """Shortfall of the growth test -> what the receiver loses beyond an intact one, dB: detectors that stop at 300, 100, 50 and 20 kHz, results/carrier_faults.csv against phase_converge.csv"""
    a = ((0, 0), (2.6, 1.6), (6., 3.6), (8.6, 6.), (13.9, 10.2)) if ms == 30 else ((0, 0), (2.6, 2.8), (6., 5.8), (8.6, 8.6), (13.9, 13.9))
    for (x, u), (y, v) in zip(a, a[1:]):
        if deficit <= y:
            return max(0., u + (v - u) * (deficit - x) / (y - x))
    return a[-1][1]


def _worst_first(v):
    """Several findings for one criterion -> the one that counts: a fault beats a pass, a pass beats 'cannot tell'."""
    order = [BAD, NOT, DEG, SUP, PRO, INC]
    return min(v, key=lambda q: order.index(q[0]))


def carriers(r):
    """Every steady carrier in a result, bare or freed of its modulation by the SDR: (result, name of the source)"""
    for k, c in (("carrier", r.get("carrier")), ("pair", (r.get("pair") or {}).get("phase"))):
        if c and c.get("found"):
            yield k, c


def judge(rs, pooled=()):
    """rs: results of analyse.dm32(), all of one kind of source. r["pair"] may hold pair.compare(). pooled: analyse.pool(). -> {criterion: dict(cls, en, he, of)}"""
    good = [r for r in rs if r.get("valid")]
    hw = bool(good) and all(r["label"] == "HARDWARE" for r in good)
    top = SUP if hw else PRO
    out, f = {}, {k: [] for k in NAMES}
    say = lambda k, c, en, he, r=None: f[k].append((c, en, he, (r or {}).get("id") or (r or {}).get("path", "")))      # noqa: E731

    for r in rs:
        if not r.get("valid"):
            e = "; ".join(f"{i['code']}: {i['text']}" for i in r["issues"] if i["level"] == "error") or "no samples"
            say("integrity", BAD, f"rejected: {e}", f"הקובץ נדחה: {e}", r)
        elif any(i["code"] == "W_OVERRUN_NO_GAP" for i in r["issues"]):
            say("integrity", DEG, "samples were lost and the file does not say where", "אבדו דגימות והקובץ לא אומר היכן", r)
        elif r["longest"][1] - r["longest"][0] < 4.5:
            say("integrity", DEG, f"longest stretch without a gap {r['longest'][1] - r['longest'][0]:.1f} s; the carrier test needs 4.5 s", f"הקטע הרציף הארוך ביותר {r['longest'][1] - r['longest'][0]:.1f} שניות; בדיקת הנושא צריכה 4.5", r)
        else:
            say("integrity", top, f"size, hash, count and gaps agree; {len(r['gaps'])} gap(s), longest stretch {r['longest'][1] - r['longest'][0]:.1f} s", f"גודל, חתימה, מניין ופערים מתאימים; {len(r['gaps'])} פערים, קטע רציף מרבי {r['longest'][1] - r['longest'][0]:.1f} שניות", r)

    bad = [r for r in rs if not r.get("valid")]
    if bad and good:
        f["integrity"].append((BAD, f"{len(bad)} of {len(rs)} files rejected and not used: {f['integrity'][[q[0] for q in f['integrity']].index(BAD)][1]}", f"{len(bad)} מתוך {len(rs)} קבצים נדחו ולא נעשה בהם שימוש", ", ".join(r.get("id") or "" for r in bad[:3])))
        f["integrity"].insert(0, f["integrity"].pop())

    for r in good:
        lost = any(i["code"] == "W_OVERRUN_NO_GAP" for i in r["issues"])
        b, p, loud = r.get("band"), r.get("pair") or {}, strong(r)
        # frequency response
        w = b and b["falls_3db_hz"]
        if p.get("gain") and p.get("gain_band_hz"):
            say("response", top, f"measured against the SDR from {p['gain_band_hz'][0]:.0f} to {p['gain_band_hz'][1]:.0f} Hz", f"נמדד מול ה-SDR בין {p['gain_band_hz'][0]:.0f} ל-{p['gain_band_hz'][1]:.0f} הרץ", r)
        if not b:
            say("response", INC, f"{r['rate']:g} samples a second: not the DM32's 8000, so nothing is said about its response", f"קצב של {r['rate']:g} דגימות בשנייה, לא 8000 של ה-DM32: לא נאמר דבר על התגובה שלו", r)
        elif loud:
            say("response", INC, "a strong signal quiets the slow part of the noise: use a recording without a signal", "אות חזק משתיק את החלק האיטי של הרעש: צריך הקלטה בלי אות", r)
        elif w and w < 1500:
            say("response", DEG, f"falls by 3 dB already at {w:.0f} Hz: slow tones pass, but the clicks around them lose area", f"נחלש ב-3dB כבר ב-{w:.0f} הרץ: הצלילים האיטיים עוברים, אבל הקליקים מאבדים שטח", r)
        elif abs(b["tilt_100_1000_db"]) > 3:
            say("response", DEG if b["tilt_100_1000_db"] > 0 else INC, f"100 Hz stands {b['tilt_100_1000_db']:+.1f} dB against 1 kHz" + ("" if b["tilt_100_1000_db"] > 0 else ": a filter, or a strong signal in the recording. Record noise alone to tell"), f"‏100 הרץ ביחס ל-1 קילוהרץ: {b['tilt_100_1000_db']:+.1f}dB" + ("" if b["tilt_100_1000_db"] > 0 else ". זה מסנן, או אות חזק בהקלטה. הקלטת רעש בלבד תכריע"), r)
        else:
            say("response", PRO, f"the spectrum is {b['tilt_100_1000_db']:+.1f} dB at 100 Hz against 1 kHz and falls by 3 dB at {f'{w:.0f} Hz' if w else 'more than the band'}. Noise shows filter and wire together, not each alone", f"הספקטרום ב-100 הרץ {b['tilt_100_1000_db']:+.1f}dB ביחס ל-1 קילוהרץ, נפילה של 3dB ב-{f'{w:.0f} הרץ' if w else 'מעבר לתחום'}. רעש מראה את המסנן והחיווט יחד", r)
        # range
        k = r["codes"]
        piles = [q for q in k["rails"] if q["piles_up"]]
        lim = min((abs(q["code"]) for q in piles), default=None)
        share = sum(q["count"] for q in piles) / r["samples"]
        if lim is None:
            say("range", top, f"no pile-up at the ends; largest value {max(abs(k['min']), k['max']) / abs(r['counts_per_hz']):.0f} Hz", f"אין הצטברות בקצות הטווח; הערך הגדול ביותר {max(abs(k['min']), k['max']) / abs(r['counts_per_hz']):.0f} הרץ", r)
        else:
            z = lim / abs(r["counts_per_hz"])
            c = top if z >= 5000 and share < 1e-3 else DEG if z >= 3300 else NOT
            say("range", c, f"samples pile up at +-{z:.0f} Hz ({share:.3%}). " + ("Harmless at this level" if c == top else "The model loses 10 dB and more when the range ends at 2.8 kHz: lower the receive gain"), f"הדגימות נערמות ב-±{z:.0f} הרץ ({share:.3%}). " + ("לא מזיק ברמה הזו" if c == top else "במודל אובדים 10dB ויותר כשהטווח נגמר ב-2.8 קילוהרץ: צריך להוריד את הגבר הקליטה"), r)
        # notch at zero frequency
        h, cs = None if loud else r.get("highpass"), [] if lost else list(carriers(r))
        span = r["longest"][1] - r["longest"][0]
        off = [c for _, c in cs if abs(c["offset_hz"]) >= 50]
        # an AFC or a capacitor drags a carrier towards zero: in the tested time it must have moved by less than 1.5 % of its distance
        still = [c for c in off if abs(c["drift_hz_s"]) * min(span, 120.) < .015 * abs(c["offset_hz"]) and c["deficit_db"] < 1.]
        afc = (r["meta"].get("afc_state") or {}).get("state")
        if h and h["evidence"] >= NOTCH:
            c = DEG if h["corner_hz"] <= UNDO[30] else NOT
            say("afc", c, f"slow frequencies are removed: corner {h['corner_hz']:.2f} Hz ({h['low_hz']:.2f} to {h['high_hz']:.2f}), evidence {h['evidence']:.0f}. A capacitor can be undone in software, an AFC must be switched off (0x73 bit 4)" + ("; the file says AFC is off" if afc == "off" else ""),
                f"תדרים איטיים מוסרים: תדר ברך {h['corner_hz']:.2f} הרץ ({h['low_hz']:.2f} עד {h['high_hz']:.2f}), עוצמת הראיה {h['evidence']:.0f}. קבל אפשר לבטל בתוכנה, AFC צריך לכבות (0x73 סיבית 4)" + ("; לפי הקובץ ה-AFC כבוי" if afc == "off" else ""), r)
        elif still:
            c = still[0]
            say("afc", top, f"a carrier {c['offset_hz']:+.0f} Hz off the center stayed there ({c['drift_hz_s']:+.2f} Hz/s) for {min(span, 120.):.0f} s", f"נושא במרחק {c['offset_hz']:+.0f} הרץ מהמרכז נשאר במקומו ({c['drift_hz_s']:+.2f} הרץ לשנייה) במשך {min(span, 120.):.0f} שניות", r)
        elif off:
            c = off[0]
            say("afc", INC, f"a carrier {c['offset_hz']:+.0f} Hz off the center moved ({c['drift_hz_s']:+.2f} Hz/s) or lost strength with time: an AFC, a capacitor, or the source itself. Compare with the SDR, and with AFC off", f"נושא במרחק {c['offset_hz']:+.0f} הרץ מהמרכז זז ({c['drift_hz_s']:+.2f} הרץ לשנייה) או נחלש עם הזמן: AFC, קבל, או המקור עצמו. צריך להשוות ל-SDR, ולהקליט גם עם AFC כבוי", r)
        elif loud:
            say("afc", INC, "a strong signal quiets the slow part of the noise: use a recording without a signal", "אות חזק משתיק את החלק האיטי של הרעש: צריך הקלטה בלי אות", r)
        elif h and h["evidence"] >= HINT:
            say("afc", INC, f"a hint of a notch at zero frequency (evidence {h['evidence']:.0f}, {NOTCH:.0f} needed): record longer", f"רמז לשקע בתדר אפס (ראיה {h['evidence']:.0f}, נדרש {NOTCH:.0f}): להקליט זמן ארוך יותר", r)
        elif h and h["high_hz"] < .1:
            say("afc", PRO, f"no notch: any corner lies under {h['high_hz']:.2f} Hz. An AFC that waits for a signal is not excluded: that needs a carrier", f"אין שקע: תדר הברך, אם קיים, מתחת ל-{h['high_hz']:.2f} הרץ. AFC שמחכה לאות לא נשלל; לזה צריך נושא", r)
        else:
            say("afc", INC, "too short to see a corner under " + (f"{h['high_hz']:.2f} Hz" if h else "1 Hz") + ": use 60 s or more, or twenty captures of 5 s", "קצר מדי בשביל לשלול תדר ברך מתחת ל-" + (f"{h['high_hz']:.2f}" if h else "1") + " הרץ: 60 שניות ומעלה, או עשרים הקלטות של 5 שניות", r)
        # carriers
        for kind, c in cs:
            src = ((r.get("sdr") or {}).get("carrier") or {}) if kind == "carrier" else {}
            sd = max(.12, abs(c["deficit_halves"][0] - c["deficit_halves"][1]) / 2, .35 if c["deficit_db"] > 2 else 0)
            hi, lo, n = c["deficit_db"] + 2 * sd, c["deficit_db"] - 2 * sd, c["cn0_dbhz"]
            c.update(sd=sd)
            tail = f"growth from 15 to 120 ms falls short by {c['deficit_db']:.1f} +- {2 * sd:.1f} dB at {n:.0f} dB-Hz"
            tailh = f"הצמיחה מ-15 ל-120ms קטנה מהצפוי ב-{c['deficit_db']:.1f} ± {2 * sd:.1f}dB, ברמה של {n:.0f}dB-Hz"
            if src.get("found") and src["deficit_db"] > .8:
                for q in ("clicks", "phase"):
                    say(q, INC, f"{tail}, but the SDR saw the same carrier wander ({src['deficit_db']:.1f} dB): the source is unsteady, not the DM32", f"{tailh}, אבל גם ה-SDR ראה שהנושא נודד ({src['deficit_db']:.1f}dB): המקור לא יציב, לא ה-DM32", r)
                continue
            low, high = (WINDOW[0] - 4 * (kind == "pair"), WINDOW[1] - 4 * (kind == "pair"))              # a strong pair shows the SDR's own modulation error, about 0.5 dB at 40 and 6 dB at 50
            low -= 2                                                             # the estimate reads up to 1.6 dB low down there
            inside = low <= n <= high
            sure = "" if src.get("found") or kind == "pair" else ". The source's own steadiness was not checked with the SDR"
            sureh = "" if src.get("found") or kind == "pair" else ". יציבות המקור עצמו לא נבדקה עם ה-SDR"
            if hi < 1. and inside and c["scale_known"]:
                say("clicks", top, "intact: " + tail, "תקין: " + tailh, r)
                say("phase", top, "a held tone gains with time as it should: " + tail, "צליל רצוף נצבר עם הזמן כמו שצריך: " + tailh, r)
            elif n < low:
                say("clicks", INC, f"the signal is too weak ({n:.0f} dB-Hz) to judge. Wanted: {WINDOW[0]:.0f} to {WINDOW[1]:.0f}", f"האות חלש מדי ({n:.0f}dB-Hz) בשביל לשפוט. צריך בין {WINDOW[0]:.0f} ל-{WINDOW[1]:.0f}", r)
                say("phase", INC, f"the signal is too weak ({n:.0f} dB-Hz) to judge", f"האות חלש מדי ({n:.0f}dB-Hz) בשביל לשפוט", r)
            elif n > high and (hi < 1. or kind == "pair"):
                say("clicks", INC, f"the signal is too strong ({n:.0f} dB-Hz): no clicks, nothing to judge. Wanted: {WINDOW[0]:.0f} to {WINDOW[1]:.0f}", f"האות חזק מדי ({n:.0f}dB-Hz): אין קליקים ואין מה לשפוט. צריך בין {WINDOW[0]:.0f} ל-{WINDOW[1]:.0f}", r)
                say("phase", INC, "the phase holds at a strong signal; that says nothing about a weak one", "הפאזה נשמרת באות חזק; זה לא מלמד על אות חלש", r)
            elif lo > .8:
                x = {t: extra(t, c["deficit_db"]) for t in (30, 60)}
                bad = NOT if x[30] >= LEAD[30] else DEG
                say("clicks", bad if n < 44 else INC, "clicks lose area, or slow noise moves the phase: " + tail + sure, "הקליקים מאבדים שטח, או שרעש איטי מזיז את הפאזה: " + tailh + sureh, r)
                say("phase", bad, f"{tail}. Expected extra loss: about {x[30]:.1f} dB at 30 ms, {x[60]:.1f} dB at 60 ms" + sure, f"{tailh}. הפסד נוסף צפוי: כ-{x[30]:.1f}dB ב-30ms, ‏{x[60]:.1f}dB ב-60ms" + sureh, r)
            else:
                say("clicks", INC, tail + ": neither clearly intact nor clearly not. Record longer", tailh + ": לא ברור. להקליט זמן ארוך יותר", r)
                say("phase", INC, tail + ": not decided", tailh + ": לא הוכרע", r)
            # gain
            if c["scale_known"] and hi < 1.5 and n <= 40:
                g = (1 / c["scale"] - 1) * 100
                say("gain", top if abs(g) < 2 else DEG, f"counts per Hz are {g:+.1f} % off the value used ({r['counts_per_hz']:.2f}). " + ("Good for 60 ms tones (2 %)" if abs(g) < 2 else "Good for 30 ms (5 %), not for 60 ms (2 %), unless corrected" if abs(g) < 5 else "Must be corrected; measured this way it can be"),
                    f"הספירות להרץ סוטות ב-{g:+.1f}% מהערך שבשימוש ({r['counts_per_hz']:.2f}). " + ("מתאים לצלילי 60ms ‏(2%)" if abs(g) < 2 else "מתאים ל-30ms ‏(5%), לא ל-60ms ‏(2%) בלי תיקון" if abs(g) < 5 else "חייבים לתקן; המדידה הזו מאפשרת זאת"), r)
            # drift
            d = abs(c["drift_hz_s"])
            if kind == "carrier":
                say("drift", top if d <= 1 else PRO if d <= 3 else DEG, f"{c['drift_hz_s']:+.2f} Hz/s, carrier and receiver together. The receiver design follows up to 3 Hz/s", f"{c['drift_hz_s']:+.2f} הרץ לשנייה, מקור ומקלט יחד. המקלט המתוכנן עוקב עד 3 הרץ לשנייה", r)
        if p.get("gain"):
            g = (p["gain"] - 1) * 100
            say("gain", top if abs(g) < 2 else DEG, f"{g:+.1f} % against the SDR", f"{g:+.1f}% מול ה-SDR", r)
        # loss against IQ
        if p.get("match", {}).get("ok") and p.get("phase", {}).get("found"):
            if p["one_antenna"]:
                say("loss", PRO, "one antenna: coherence and level can be compared; the loss itself still needs a decoded signal at several levels", "אנטנה אחת: אפשר להשוות קוהרנטיות ורמה; ההפסד עצמו עדיין דורש אות מפוענח בכמה רמות", r)
            else:
                say("loss", INC, "two antennas saw two different levels: the loss in dB cannot be read from this pair. The phase can be judged, see there", "שתי אנטנות ראו שתי רמות שונות: אי אפשר לקרוא מהזוג הזה הפסד ב-dB. את הפאזה כן אפשר לשפוט", r)
        elif p.get("match", {}).get("ok") and not p["same"]:
            say("loss", INC, "the recordings fit in time, but nothing shows that both hold the same transmission", "ההקלטות מתאימות בזמן, אבל אין הוכחה ששתיהן מכילות את אותו שידור", r)
        elif p and not p.get("match", {}).get("ok"):
            say("loss", INC, "the recordings could not be matched: " + p["match"]["why"], "לא הצלחנו להתאים בין ההקלטות: " + p["match"]["why"], r)

    for q in pooled:
        h, name = q["highpass"], dict(id=" + ".join(q["of"][:3]) + (" ..." if len(q["of"]) > 3 else ""))
        if h and h["evidence"] >= NOTCH:
            say("afc", DEG if h["corner_hz"] <= UNDO[30] else NOT, f"{len(q['of'])} recordings together ({q['seconds']:.0f} s): slow frequencies are removed, corner {h['corner_hz']:.2f} Hz ({h['low_hz']:.2f} to {h['high_hz']:.2f}), evidence {h['evidence']:.0f}",
                f"{len(q['of'])} הקלטות יחד ({q['seconds']:.0f} שניות): תדרים איטיים מוסרים, תדר ברך {h['corner_hz']:.2f} הרץ ({h['low_hz']:.2f} עד {h['high_hz']:.2f}), עוצמת הראיה {h['evidence']:.0f}", name)
        elif h and h["high_hz"] < .2:
            say("afc", PRO, f"{len(q['of'])} recordings together ({q['seconds']:.0f} s): no notch, any corner lies under {h['high_hz']:.2f} Hz. An AFC that waits for a signal is not excluded", f"{len(q['of'])} הקלטות יחד ({q['seconds']:.0f} שניות): אין שקע, תדר הברך, אם קיים, מתחת ל-{h['high_hz']:.2f} הרץ. AFC שמחכה לאות לא נשלל", name)

    miss = dict(integrity=("no recording", "אין הקלטה"), response=("no usable recording", "אין הקלטה שמישה"), range=("no usable recording", "אין הקלטה שמישה"), clicks=("needs a weak steady carrier or a pair with an SDR. Noise alone cannot tell: with today's unknowns a guess about a stop at 50 kHz or more is right 50 to 60 % of the time (results/noise_only_power.csv)", "צריך נושא חלש ויציב או זוג הקלטות עם SDR. רעש לבדו לא מגלה: עם מה שלא ידוע היום, ניחוש אם הגלאי נעצר ב-50 קילוהרץ ומעלה צודק ב-50 עד 60 אחוז"),
                gain=("needs a weak steady carrier or a strong modulated signal beside an SDR", "צריך נושא חלש ויציב, או אות מאופנן חזק לצד SDR"), afc=("no usable recording", "אין הקלטה שמישה"), phase=("needs a weak steady carrier or a pair with an SDR", "צריך נושא חלש ויציב או זוג הקלטות עם SDR"), drift=("needs a steady carrier", "צריך נושא יציב"),
                loss=("needs both receivers on one antenna with a splitter", "צריך את שני המקלטים על אנטנה אחת עם מפצל"))
    for k in NAMES:
        if k.startswith("lrd"):
            continue
        v = _worst_first(f[k]) if f[k] else (INC, *miss[k], "")
        if v[0] == SUP and k in TWICE and len({q[3] for q in f[k] if q[0] == SUP}) < 2:
            v = (PRO, v[1] + ". One recording only: a second one that agrees is needed", v[2] + ". הקלטה אחת בלבד: צריך עוד אחת שמסכימה איתה", v[3])
        out[k] = dict(cls=v[0], en=v[1], he=v[2], of=v[3], all=[dict(cls=a, en=b, he=c, of=d) for a, b, c, d in f[k]])
    if not good:
        for k in NAMES:
            if k != "integrity":
                out[k] = dict(cls=BAD, en="no valid recording", he="אין הקלטה תקינה", of="", all=[])
        return out
    # level tells the two causes of a phase fault apart
    cs = [(c["cn0_dbhz"], c["deficit_db"]) for r in good for _, c in carriers(r)]
    if len(cs) > 1 and out["phase"]["cls"] in WORSE:
        (a, da), (b, db) = min(cs), max(cs)
        if b - a > 6:
            slow = db > da + 1
            out["phase"]["en"] += ". From weak to strong the shortfall " + ("grows: slow phase noise or a wandering source, not the clicks" if slow else "stays or falls: the clicks")
            out["phase"]["he"] += ". מאות חלש לחזק החוסר " + ("גדל: רעש פאזה איטי או מקור נודד, לא הקליקים" if slow else "נשאר או קטן: הקליקים")
            if slow and out["clicks"]["cls"] in WORSE:
                out["clicks"].update(cls=INC, en="the shortfall grows with level: slow phase noise hides what the clicks do", he="החוסר גדל עם הרמה: רעש פאזה איטי מסתיר את מצב הקליקים")
    # the candidates
    h = max((r["highpass"] for r in [*(r for r in good if not strong(r)), *pooled] if r.get("highpass") and r["highpass"]["evidence"] >= NOTCH), key=lambda q: q["corner_hz"], default=None)
    d = max((c["deficit_db"] for r in good for _, c in carriers(r)), default=None) if out["phase"]["cls"] in WORSE else 0.
    g = out["gain"]
    for ms, k in ((30, "lrdm30"), (60, "lrdm60")):
        x = extra(ms, d or 0.)
        hurt = [q for q in ("range", "drift", "response") if out[q]["cls"] in WORSE]
        y = hp_loss(ms, h["corner_hz"]) if h else 0.
        need = [q for q in ("clicks", "afc", "gain", "range") if out[q]["cls"] in (INC, BAD)]
        if out["range"]["cls"] == NOT:
            v = (NOT, "as recorded the samples clip too early; with a lower gain it is open again", "ברמת ההגבר שבהקלטה הדגימות נחתכות מוקדם מדי; בהגבר נמוך יותר השאלה נפתחת מחדש")
        elif h and h["corner_hz"] > UNDO[ms]:
            v = (NOT, f"corner {h['corner_hz']:.1f} Hz is beyond the {UNDO[ms]:.0f} Hz that can be undone", f"תדר ברך {h['corner_hz']:.1f} הרץ גבוה מ-{UNDO[ms]:.0f} הרץ שאפשר לבטל")
        elif x + 1e-9 >= LEAD[ms]:
            v = (NOT, f"about {x:.1f} dB lost: no better than LRD-L", f"אובדים כ-{x:.1f}dB: לא טוב יותר מ-LRD-L")
        elif x > 1.5 or y > 1.5:
            v = (DEG, (f"about {x:.1f} dB lost to the phase fault" if x > 1.5 else "") + (" and " if x > 1.5 and y > 1.5 else "") + (f"{y:.1f} dB to the slow-frequency cut unless undone" if y > 1.5 else "") + f"; it leads LRD-L by {LEAD[ms]:.1f} dB when all is well",
                 (f"כ-{x:.1f}dB אובדים בגלל תקלת הפאזה" if x > 1.5 else "") + (" ו-" if x > 1.5 and y > 1.5 else "") + (f"‏{y:.1f}dB בגלל חיתוך התדרים האיטיים אם לא יבוטל" if y > 1.5 else "") + f"; היתרון על LRD-L כשהכול תקין הוא {LEAD[ms]:.1f}dB")
        elif hurt:
            v = (DEG, "a fault that costs range: " + ", ".join(NAMES[q][0].lower() for q in hurt) + ". See there", "תקלה שעולה בטווח: " + ", ".join(NAMES[q][1] for q in hurt) + ". הפירוט שם")
        elif need:
            v = (INC, "open: " + ", ".join(NAMES[q][0].lower() for q in need), "פתוח: " + ", ".join(NAMES[q][1] for q in need))
        else:
            v = (PRO, "every assumption that was tested holds" + ("" if g["cls"] != DEG else ", with the gain corrected") + ". Still missing: a known transmission decoded at measured levels", "כל ההנחות שנבדקו מתקיימות" + ("" if g["cls"] != DEG else ", אחרי תיקון ההגבר") + ". עדיין חסר: שידור ידוע שמפוענח ברמות נמדדות")
        out[k] = dict(cls=v[0], en=v[1], he=v[2], of="", all=[])
    if h and h["corner_hz"] > 5:
        v = (DEG, f"corner {h['corner_hz']:.1f} Hz: the model was tried up to 5 Hz", f"תדר ברך {h['corner_hz']:.1f} הרץ: המודל נבדק עד 5 הרץ")
    elif out["response"]["cls"] in WORSE and out["response"]["en"].startswith("falls"):
        v = (DEG, "the narrow band costs its +-1.4 kHz tones level", "הפס הצר מחליש את הצלילים שלו ב-±1.4 קילוהרץ")
    else:
        v = (PRO if hw or good else INC, "needs neither whole clicks nor an intact phase, and stands a high-pass up to 5 Hz. Nothing here speaks against it; its threshold (30.3 dB-Hz) is a model value", "לא צריך קליקים שלמים או פאזה תקינה, ועומד בסינון עד 5 הרץ. אין כאן ממצא נגדו; הסף שלו (30.3dB-Hz) הוא ערך של מודל")
    out["lrdl"] = dict(cls=v[0], en=v[1], he=v[2], of="", all=[])
    return out


def groups(rs):
    """Recordings of different origin are never judged together."""
    out = {}
    for r in rs:
        out.setdefault(r["label"], []).append(r)
    return out
