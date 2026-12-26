# SPDX-License-Identifier: MIT
"""The Hebrew summary of one experiment, as data and as a self-contained printable page (FP3.1 S6).

It states what was counted, what is unknown and what is missing. It never states a maximum range: only that a limit
held up to a checkpoint, and whether a failing checkpoint beyond it was found. Standard library only.
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Optional

from . import labstats
from . import measure as M
from .reconcile import NOT_RECEIVED, RECEIVED, UNKNOWN, reconcile

LINK_HE = {M.A_TO_B: "A אל B", M.B_TO_A: "B אל A"}
TRAFFIC_HE = {"voice": "קול", "message": "טקסט", "position": "מיקום"}
CODEC_HE = {"imbe_4400": "IMBE 4400", "codec2_3200": "Codec2 3200", "codec2_1600": "Codec2 1600"}
RANGE_HE = {"voice": "קול", "text": "טקסט", "position": "מיקום", "recovery": "התאוששות"}
LOC_HE = {"observed": "נצפה", "interpolated": "באינטרפולציה", "estimated": "מוערך", "unlocated": "ללא מיקום"}
CATEGORY_HE = {"HARDWARE": "חומרה", "OWNER-REPORTED": "דיווח בעלים", "SIMULATION": "סימולציה",
               "SYNTHETIC": "סינתטי", "HOST": "מחשב בלבד"}
META_HE = (("mode", "מצב הפעלה"), ("antennas", "אנטנות"), ("installation", "התקנה"), ("environment", "סביבה"),
           ("frequency_hz", "תדר (Hz)"), ("power_setting", "הגדרת הספק (לא נמדד)"))


def build(experiment: dict, records: list, *, ranges: dict, location: dict) -> dict:
    """``experiment``: {id, meta}. ``location``: {class: count} from position association."""
    meta = experiment.get("meta") or {}
    rec = reconcile(records)
    rates = {}
    for link, by_traffic in rec["counts"].items():
        for traffic, c in by_traffic.items():
            # a transmission nobody declared is known only because it arrived, so it cannot enter a rate. While some
            # declared ones are unknown there is no rate either, only the bounds they leave.
            got, lost = c["declared_" + RECEIVED], c["declared_" + NOT_RECEIVED]
            unknown = c["sent_declared"] - got - lost
            rates.setdefault(link, {})[traffic] = {
                **c, "sent": c["sent_declared"] + c["undeclared"],
                "rate": labstats.wilson(got, got + lost) if got + lost and not unknown else None,
                "bounds": {"lo": got / c["sent_declared"], "hi": (got + unknown) / c["sent_declared"],
                           "n": c["sent_declared"]} if unknown else None}
    voice = {}
    for link in (M.A_TO_B, M.B_TO_A):
        mine = [r for r in records if r.link == link]
        frames = labstats.frame_delivery(mine)
        withloss = [r for r in labstats.received_calls(mine) if r.value("frames_expected")]
        good = sum((r.value("frames_received") or 0) >= 0.9 * r.value("frames_expected") for r in withloss)
        heard = [r for r in mine if r.observer == labstats.RECEIVER[link] and r.get("words_total") is not None
                 and r.value("words_total")]
        words = None
        if heard:
            total = int(sum(r.value("words_total") for r in heard))
            words = labstats.wilson(int(sum(r.value("words_correct") or 0 for r in heard)), total)
        counted = rec["counts"].get(link, {}).get("voice") or {}
        sent_n = counted.get("sent_declared", 0)
        unknown = sent_n - counted.get("declared_" + RECEIVED, 0) - counted.get("declared_" + NOT_RECEIVED, 0)
        of = max(len(withloss), sent_n)                     # a declared call that was missed is not available
        voice[link] = {"frames": frames,
                       "availability_proxy": labstats.wilson(good, of) if withloss and not unknown else None,
                       "words": words}
    missing = [he for key, he in (("antennas", "אנטנות"), ("installation", "התקנה"), ("mode", "מצב הפעלה"))
               if not meta.get(key)]
    radios = meta.get("radios") or {}
    for who in ("A", "B"):
        if not (radios.get(who) or {}).get("firmware"):
            missing.append(f"קושחה של {who}")
    cats = sorted({r.category for r in records})
    times = [r.utc for r in records if r.type != "marker"] or [r.utc for r in records]
    recovery = [e["duration_s"] for e in labstats.recovery_events(records)]
    warnings = []
    if not records:
        warnings.append("אין רשומות בניסוי.")
    if cats and cats != ["HARDWARE"]:
        warnings.append("לא כל הנתונים נמדדו בחומרה: " + ", ".join(CATEGORY_HE[c] for c in cats)
                        + ". אין להסיק מכאן על טווח אמיתי.")
    if missing:
        warnings.append("חסרים פרטי ניסוי: " + ", ".join(missing) + ".")
    if any(c[UNKNOWN] for by in rec["counts"].values() for c in by.values()):
        warnings.append("יש שידורים שתוצאתם לא ידועה. הם אינם נספרים כהצלחה או ככישלון.")
    if any(c["undeclared"] for by in rec["counts"].values() for c in by.values()):
        warnings.append("יש שידורים שלא הוצהרו כנשלחו. שידור שלא נקלט ולא הוצהר אינו ידוע, ולכן אין לגביהם שיעור קבלה.")
    if rec["ambiguous_entries"]:
        warnings.append(f"{rec['ambiguous_entries']} רשומות לא שויכו בוודאות לשידור.")
    if any(c.get("suspect") for c in rec["clocks"].values()):
        warnings.append("שעון של אחד היומנים שונה משל השולח בשיעור שאינו ידוע: רשומות ללא מזהה לא שויכו לפי זמן.")
    if any(c["basis"] in ("unverified", "insufficient") for c in rec["clocks"].values()):
        warnings.append("התאמת השעונים בין היומנים לא אומתה: שיוך לפי זמן מניח שעונים מסונכרנים.")
    if not any(voice[k]["words"] for k in voice):
        warnings.append("הבנת דיבור אנושית לא נמדדה.")
    if any(v["frames"] and v["frames"]["transmissions"] < 20 for v in voice.values()):
        warnings.append("פחות מ־20 שידורי קול בכיוון אחד לפחות: רווחי הסמך רחבים.")
    return {"schema": "m17link.lab.report", "version": 1, "id": experiment.get("id"), "meta": meta,
            "from": min(times) if times else None, "to": max(times) if times else None, "categories": cats,
            "codecs": sorted({r.codec for r in records if r.codec}), "counts": rates, "voice": voice,
            "location": location, "recovery_s": labstats.summarize(recovery), "ranges": ranges,
            "limits": {k: limit_sentence(k, v) for k, v in ranges["metrics"].items()},
            "duplicates": rec["duplicate_events"] + rec["duplicate_attempts"], "ambiguous": rec["ambiguous_entries"],
            "warnings": warnings}


def limit_sentence(name: str, m: dict) -> str:
    """Never "maximum range": a bound exists only when a checkpoint beyond the best one failed."""
    best = m.get("farthest_met_km")
    states = {p["km"]: p["state"] for p in m.get("points", [])}
    if best is None:
        failed = [k for k, s in states.items() if s == "not_met"]
        return f"לא עמד כבר ב־{min(failed):g} ק״מ" if failed else "לא נקבע: אין מספיק ראיות"
    beyond = [k for k, s in sorted(states.items()) if k > best and s == "not_met"]
    if beyond:
        return f"עמד עד {best:g} ק״מ; לא עמד ב־{beyond[0]:g} ק״מ"
    return f"עמד ב־{best:g} ק״מ; גבול לא נמצא (לא נבדקה נקודה רחוקה יותר שנכשלה)"


def _ltr(v) -> str:
    return f'<bdi dir="ltr">{escape(str(v))}</bdi>'


def _ci(c: Optional[dict]) -> str:
    if not c:
        return "לא זמין"
    return _ltr(f"{c['p']:.0%} [{c['lo']:.0%}–{c['hi']:.0%}] n={c['n']}")


def _bounds(b: dict) -> str:
    return "אין שיעור; בין " + _ltr(f"{b['lo']:.0%}") + " ל־" + _ltr(f"{b['hi']:.0%}") + f" מתוך {b['n']}"


def _table(head: list, rows: list) -> str:
    h = "".join(f"<th>{x}</th>" for x in head)
    b = "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{b or '<tr><td>אין נתונים</td></tr>'}</tbody></table>"


def _when(t: Optional[float]) -> str:
    return "לא ידוע" if t is None else _ltr(datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"))


def to_html(rep: dict) -> str:
    """One file, no script and no external resource: opens offline and prints."""
    meta = rep["meta"]
    radios = meta.get("radios") or {}
    duration = "לא ידוע" if rep["from"] is None else _ltr(f"{(rep['to'] - rep['from']) / 60:.0f}") + " דקות"
    out = [f"<h1>סיכום ניסוי: {escape(str(meta.get('name') or rep['id']))}</h1>"]
    out += [f'<p class="warn">⚠ {escape(w)}</p>' for w in rep["warnings"]]
    out.append(_table(["שדה", "ערך"], [
        ["מזהה", _ltr(rep["id"])], ["התחלה", _when(rep["from"])], ["סיום", _when(rep["to"])], ["משך", duration],
        ["מקור הנתונים", ", ".join(CATEGORY_HE[c] for c in rep["categories"]) or "לא ידוע"],
        ["קידוד קול", _ltr(", ".join(CODEC_HE.get(c, c) for c in rep["codecs"])) if rep["codecs"] else "לא ידוע"],
        *[[he, _ltr(meta[k]) if meta.get(k) else "לא נרשם"] for k, he in META_HE]]))
    out.append("<h2>מכשירים</h2>" + _table(["מכשיר", "אות קריאה", "קושחה"], [
        [who, _ltr((radios.get(who) or {}).get("callsign") or "—"),
         _ltr((radios.get(who) or {}).get("firmware")) if (radios.get(who) or {}).get("firmware") else "לא נרשמה"]
        for who in ("A", "B")]))
    out.append("<h2>ספירות לפי כיוון</h2>" + _table(
        ["כיוון", "סוג", "נשלחו", "התקבלו", "לא התקבלו", "לא ידוע", "אושרו", "כפילויות", "שיעור קבלה [95%]"],
        [[LINK_HE[link], TRAFFIC_HE[t], c["sent"], c[RECEIVED], c[NOT_RECEIVED], c[UNKNOWN], c["acknowledged"],
          c["duplicate_observations"], _ci(c["rate"]) if not c.get("bounds") else _bounds(c["bounds"])]
         for link, by in sorted(rep["counts"].items()) for t, c in sorted(by.items())]))
    out.append("<h2>קול</h2>" + _table(
        ["כיוון", "מסגרות (בשידורים שנקלטו)", "שידורים עם ≤10% אובדן (מדד עקיף)", "מילים שהובנו (מאזין)"],
        [[LINK_HE[k], _ci(v["frames"]), _ci(v["availability_proxy"]), _ci(v["words"]) if v["words"] else "לא נמדד"]
         for k, v in rep["voice"].items()]))
    out.append("<h2>ודאות המיקום של מדידות הקול והאות</h2>" + _table(
        list(LOC_HE.values()), [[rep["location"].get(k, 0) for k in LOC_HE]]))
    r = rep["recovery_s"]
    out.append("<h2>זמן התאוששות</h2><p>" + (_ltr(f"median {r['median']:.0f}s, p95 {r['p95']:.0f}s, n={r['n']}")
                                             if r else "לא נמדד") + "</p>")
    out.append("<h2>גבולות שנצפו (בנקודות שנמדדו בלבד)</h2>" + _table(
        ["סוג", "תוצאה"], [[RANGE_HE[k], v] for k, v in rep["limits"].items()]))
    if not rep["ranges"]["field_evidence"]:
        out.append('<p class="warn">⚠ אין ראיית שטח: אין לפרסם מספרי טווח.</p>')
    return ('<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><title>סיכום ניסוי</title><style>'
            "body{font-family:system-ui,Arial,sans-serif;margin:1.5rem;color:#111}table{border-collapse:collapse;"
            "width:100%;margin:.5rem 0;font-size:.9rem}th,td{border:1px solid #999;padding:.25rem .5rem;text-align:right}"
            ".warn{border:1px solid #b45309;background:#fef3c7;padding:.4rem .6rem}@media print{body{margin:0}"
            "tr,table{break-inside:avoid}}</style>" + "".join(out) + "</html>\n")
