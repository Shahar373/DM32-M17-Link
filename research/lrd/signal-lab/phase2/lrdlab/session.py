# SPDX-License-Identifier: MIT
"""Recordings -> results -> one HTML file that needs nothing else: no server, no network, no font, no library. The same recordings give the same file."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import __version__, analyse as A, capture as C, decide as D, iq as I, pair as Q

HERE = Path(__file__).resolve().parent


def analyse(capture, sdr=None, offset_hz=None, one_antenna=False, limit_s=None, center=None, order=None):
    """One capture, with the SDR's recording of the same time beside it if there is one. offset_hz: where the DM32's channel lies from the SDR's center; computed when both files say their frequency"""
    c = C.read(capture, limit_s)
    try:
        r = A.dm32(c)
    except Exception as e:                                                   # noqa: BLE001: one odd file must not take the others' report with it
        c = C.Capture(c.x[:0], c.meta if isinstance(c.meta.get("extensions", {}), dict) else {}, [*c.issues, C.Issue("error", "L_FAILED", f"the analysis failed on this file: {type(e).__name__}: {e}")], c.path)
        r = A.dm32(C.Capture(c.x, {k: v for k, v in c.meta.items() if k != "gain_calibration"}, c.issues, c.path))
    r["id"] = r["id"] if isinstance(r.get("id"), str) and r["id"] else Path(c.path).name
    r["path"] = Path(c.path).name
    if sdr:
        q = I.load(sdr, center=center, order=order, seconds=600)
        f = c.meta.get("center_frequency_hz")
        if offset_hz is None:
            if not f or not q.center:
                raise ValueError("where does the DM32's channel lie in the SDR recording? Neither file says enough: give --offset in Hz from the SDR's center")
            offset_hz = f - q.center
        r["sdr"] = s = A.sdr(q, offset_hz)
        s["path"] = Path(q.path).name
        if c.ok and s["valid"] and c.rate == 8000:
            a, b = c.longest()
            u, v = max(q.segments(), key=lambda w: w[1] - w[0])
            r["pair"] = p = Q.compare(c.x[a:b], I.channel(q, offset_hz, a=u, b=v), r["counts_per_hz"], one_antenna)
            t = c.time_of(a)
            if p["match"]["ok"] and t is not None:
                p["match"]["sdr_lead_s"] = p["match"]["lag_s"] + u / q.rate - t / c.rate               # from file start to file start; the lag counts from the stretches compared
        if r["label"] == "HARDWARE" and s["label"] == "SYNTHETIC":
            r["label"] = "SYNTHETIC"
            r["issues"].append(dict(level="warning", code="L_MIXED", text="a hardware capture beside a synthetic SDR recording: the pair counts as synthetic"))
    return r


def plain(j, label, rejected=0):
    """The judgement in sentences for everybody -> (en, he)"""
    c = {k: v["cls"] for k, v in j.items()}
    en, he = [], []

    def add(e, h):
        en.append(e)
        he.append(h)
    if label == "UNKNOWN":
        add("The file does not say, or says unreadably, where this recording comes from. Nothing is concluded about your radio.", "הקובץ לא אומר, או שאי אפשר לקרוא ממנו, מאיפה ההקלטה. לא מוסקת ממנה שום מסקנה על המכשיר שלך.")
    elif label != "HARDWARE":
        add("These recordings were made up by a computer to try the software. They say nothing about your radio.", "ההקלטות האלה נוצרו במחשב כדי לבדוק את התוכנה. הן לא אומרות כלום על המכשיר שלך.")
    if c["integrity"] == D.BAD or rejected:
        add("At least one file is damaged or does not fit its description and was not used.", "לפחות קובץ אחד פגום או לא מתאים לתיאור שלו, ולא נעשה בו שימוש.")
        if all(v == D.BAD for v in c.values()):
            return en, he
    if c["phase"] == D.PRO and label == "HARDWARE":
        add("In this one recording a long, weak tone survived the receiver. A second recording that agrees is needed.", "בהקלטה האחת הזו צליל ארוך וחלש עבר את המקלט בשלמותו. צריך עוד הקלטה שמסכימה איתה.")
    elif c["phase"] in (D.SUP, D.PRO):
        add("A long, weak tone survives the receiver. That is what the sensitive mode (LRD-M) needs.", "צליל ארוך וחלש עובר את המקלט בשלמותו. זה מה שהמצב הרגיש (LRD-M) צריך.")
    elif c["phase"] in (D.DEG, D.NOT):
        add("A long, weak tone loses strength inside the receiver. The sensitive mode (LRD-M) would gain less than planned.", "צליל ארוך וחלש נפגע בתוך המקלט. המצב הרגיש (LRD-M) ירוויח פחות מהמתוכנן.")
    else:
        add("Whether a long, weak tone survives the receiver is still open. Noise alone cannot answer it.", "עדיין לא ידוע אם צליל ארוך וחלש עובר את המקלט בשלמותו. הקלטת רעש לבדה לא יכולה לענות על זה.")
    if c["afc"] in (D.DEG, D.NOT):
        add("Something in the receiver takes slow signals away: a component on the board, or automatic tuning (AFC).", "משהו במקלט מוחק אותות איטיים: רכיב על הלוח, או כוונון תדר אוטומטי (AFC).")
    if c["gain"] == D.DEG:
        add("The size of the samples differs from the assumed one. It was measured here and can be corrected in software.", "קנה המידה של הדגימות שונה מההנחה. הוא נמדד כאן ואפשר לתקן אותו בתוכנה.")
    if c["range"] in (D.DEG, D.NOT):
        add("The samples are cut off at the top: the receive gain is too high.", "הדגימות נחתכות למעלה: הגבר הקליטה גבוה מדי.")
    if c["lrdm30"] in (D.NOT,) and c["lrdm60"] in (D.NOT,):
        add("With this receiver the sensitive mode is not worth it. The simpler mode (LRD-L) remains.", "עם מקלט כזה המצב הרגיש לא משתלם. נשאר המצב הפשוט יותר (LRD-L).")
    else:
        add("The simpler mode (LRD-L) stays possible either way.", "המצב הפשוט יותר (LRD-L) נשאר אפשרי בכל מקרה.")
    return en, he


def _short(v):
    if isinstance(v, (float, np.floating)):
        return None if not math.isfinite(v) else float(f"{v:.5g}")
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    if isinstance(v, np.ndarray):
        return [_short(q) for q in v.tolist()]
    if isinstance(v, dict):
        return {str(k): _short(q) for k, q in v.items()}
    if isinstance(v, (list, tuple)):
        return [_short(q) for q in v]
    return v


def build(rs, wave_s=60., lang="he"):
    """Results -> everything the page shows, as one JSON-able dictionary"""
    pooled = A.pool(rs)
    for r in rs:
        r["judge"] = D.judge([r])
    g = []
    for label, v in sorted(D.groups(rs).items(), key=lambda k: k[0] != "HARDWARE"):
        j = D.judge(v, [q for q in pooled if q["label"] == label])
        e, h = plain(j, label, sum(not r["valid"] for r in v))
        if len({str(x.get("scene")) for r in v if isinstance(x := r["meta"].get("extensions"), dict)}) > 1:
            e.insert(1, "Each demo recording carries another fault on purpose, so the joint table below shows the worst of all of them. Look at one recording at a time.")
            h.insert(1, "בכל הקלטת הדגמה הוכנסה תקלה אחרת בכוונה, ולכן הטבלה המשותפת למטה מציגה את הגרוע מכולן. כדאי להסתכל על כל הקלטה לבד.")
        g.append(dict(label=label, judge=j, plain=(e, h)))
    out = _short(dict(version=__version__, lang=lang, names=D.NAMES, groups=g, captures=rs, pooled=pooled, model=json.loads((HERE / "model.json").read_text("utf-8"))))
    n = int(wave_s * 8000)
    for r in out["captures"]:
        r.pop("slow", None)
        if r.get("wave"):
            r["wave"] = r["wave"][:(n * 2 + 2) // 3 * 4]
    return out


def html(data):
    s = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return (HERE / "page.html").read_text("utf-8").replace("/*DATA*/", s)


def report(rs, path, **k):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html(build(rs, **k)), "utf-8", newline="\n")
    return p


def summary(rs):
    """Text for the console"""
    pooled, out = A.pool(rs), []
    for label, v in D.groups(rs).items():
        out.append(f"\n[{label}] {len(v)} recording(s)")
        for k, q in D.judge(v, [p for p in pooled if p["label"] == label]).items():
            out.append(f"  {D.NAMES[k][0]:27} {q['cls']:29} {q['en']}")
    return "\n".join(out)
