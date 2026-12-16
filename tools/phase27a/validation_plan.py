#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A: the Phase 27B physical validation plan for Preview 1 RC1, from one source.

Writes three files that cannot drift apart:
  docs/phase27a/HARDWARE_VALIDATION_PLAN.md            the plan (English), sections A to M, test IDs, stop conditions
  docs/phase27a/package/VALIDATION_CHECKLIST_HE.md     the printable Hebrew checklist (PASS / FAIL / NOT TESTED)
  docs/phase27a/package/validation_form.html           an offline form: results, notes, JSON export / import

Phase 27A runs none of these tests: they are for the owner, on the owner's radio, in Phase 27B, after the owner's own
decision to install. Nothing here connects to anything.

    python tools/phase27a/validation_plan.py [--check]
"""
from __future__ import annotations

import argparse
import html
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/phase27a/HARDWARE_VALIDATION_PLAN.md"
CHECK = ROOT / "docs/phase27a/package/VALIDATION_CHECKLIST_HE.md"
FORM = ROOT / "docs/phase27a/package/validation_form.html"
VERSION = "27B-plan-1"

# stop: True = a FAIL here stops Phase 27B (see STOP below); tx: the test transmits (owner's licence, own frequency)
# (id, English title, Hebrew title, Hebrew steps, Hebrew expected result, stop, tx)
SECTIONS = [
    ("A", "Before installation: identity and state", "לפני ההתקנה: זיהוי ומצב", [
        ("A1", "Radio identity", "זיהוי המכשיר", "לרשום את הדגם, גרסת החומרה ומספר הסידורי מהתווית ומתפריט המכשיר.",
         "הדגם DM-32UV (DM32.NRF.01.049 או מה שרשום בפועל). כל ערך שונה נרשם ומפסיקים.", True, False),
        ("A2", "Firmware installed now", "הקושחה המותקנת כעת", "לרשום את גרסת הקושחה שמוצגת במכשיר (מסך הפתיחה/מידע).",
         "הגרסה ידועה ונרשמה. אם אינה ידועה: לרשום 'לא ידוע' ולא להמשיך עד שמתברר.", True, False),
        ("A3", "Battery", "סוללה", "טעינה מלאה לפני כל התקנה.", "מעל 80%. אסור להתקין עם סוללה חלשה.", True, False),
        ("A4", "Cable and COM port", "כבל ויציאת COM", "לחבר את כבל התכנות ולבדוק במנהל ההתקנים איזו יציאה נוצרה.",
         "יציאה אחת חדשה (למשל CH340). לרשום את שמה בפועל; לא להניח COM4.", True, False),
        ("A5", "Codeplug export", "גיבוי תוכנית הערוצים", "לייצא את תוכנית הערוצים עם תוכנת התכנות הרגילה.",
         "קובץ נשמר בשני מקומות.", False, False),
    ]),
    ("B", "Backups verified", "אימות הגיבויים", [
        ("B1", "Backups exist", "הגיבויים קיימים", "לבדוק את C:\\dm32\\backup: progmem.bin, q128.bin, cal_page.bin, SHA256SUMS.txt.",
         "כל הקבצים קיימים, בגדלים 1 MiB ו-16 MiB.", True, False),
        ("B2", "Hashes match", "התאמת טביעות SHA-256", "להריץ את בדיקת הגיבוי (BACKUP_VERIFICATION_HE.md).",
         "כל טביעה תואמת ל-SHA256SUMS.txt; שתי הקריאות זהות.", True, False),
        ("B3", "Offline copy", "עותק לא מקוון", "להעתיק את תיקיית הגיבוי לכונן נוסף שאינו מחובר תמיד.",
         "עותק נוסף קיים ונבדק בטביעות.", True, False),
    ]),
    ("C", "Recovery readiness", "מוכנות לשחזור", [
        ("C1", "Stock firmware file", "קובץ הקושחה המקורית", "לבדוק את DM32_NRF_049_20251017.bin.",
         "גודל 873,964 בתים ו-SHA-256 שמתחיל ב-aff6b4dc ונגמר ב-52dd.", True, False),
        ("C2", "Recovery route read", "דרך השחזור נקראה", "לקרוא את RECOVERY_HE.md מההתחלה עד הסוף לפני ההתקנה.",
         "ברור מה עושים אם המכשיר לא עולה (R1), ומה דרך החירום (B) ומה היא מוחקת.", True, False),
        ("C3", "Recovery tools present", "כלי השחזור במחשב", "לוודא שכלי השחזור ותוכנת התכנות המקורית מותקנים ונפתחים.",
         "נפתחים בלי שגיאה, בלי להתחבר למכשיר.", True, False),
    ]),
    ("D", "Installation (owner's decision)", "ההתקנה (החלטת הבעלים)", [
        ("D1", "Image identity", "זהות קובץ הקושחה", "להריץ VERIFY_RC1_IMAGE.bat בתיקיית הקובץ (או Get-FileHash), מול firmware/FINAL_BUILD_EVIDENCE.json.",
         "PASS: הטביעה והגודל זהים לראיה הסופית (קומיט 1579c0e; שלוש בניות נקיות נתנו אותה טביעה).", True, False),
        ("D2", "Install by the documented route", "התקנה בדרך המתועדת", "להתקין רק בדרך שבמסמך ההתקנה של הפרויקט, ידנית.",
         "ההתקנה הסתיימה בלי שגיאה. אין כלי שמתקין אוטומטית.", True, False),
        ("D3", "First boot", "הפעלה ראשונה", "לכבות ולהדליק.", "המכשיר עולה תוך פחות מ-10 שניות.", True, False),
    ]),
    ("E", "First boot and identity", "עלייה וזיהוי", [
        ("E1", "Boot screen", "מסך פתיחה", "להסתכל על מסך הפתיחה.", "מסך הפתיחה A של M17Link מופיע ונעלם.", False, False),
        ("E2", "Device info", "מידע מכשיר", "OK 8 9.", "פרופיל m17link-preview, גרסה תואמת ל-BUILD_MANIFEST.json, 'רישום קריסה: לא'.", True, False),
        ("E3", "Settings kept", "ההגדרות נשמרו", "לבדוק ערוצים, אזורים, אות קריאה.", "זהים לפני ההתקנה.", True, False),
        ("E4", "Calibration kept", "הכיול נשמר", "לבדוק קליטה בערוץ מוכר (S-meter דומה לפני).", "אין שינוי ניכר.", True, False),
        ("E5", "No TX permission after restart", "אין היתר שידור אחרי הפעלה מחדש",
         "M17 > 7 (יישומי M17 וקישור) > Remote TX.", "כבוי אחרי כל הפעלה מחדש.", True, False),
    ]),
    ("F", "Navigation and screens", "ניווט ומסכים", [
        ("F1", "M17 screen rows", "שורות מסך M17", "OK 8, לגלול עד הסוף.", "9 שורות: ... 8 בדיקת שמע, 9 מידע מכשיר.", False, False),
        ("F2", "Back and held Back", "חזרה וחזרה ארוכה", "מכל מסך: Back שלוש פעמים; ואז החזקת Back.", "חוזר לבית בכל מקרה.", False, False),
        ("F3", "No duplicate row", "אין שורה כפולה", "OK 8 7.", "אין שורת 'בדיקת שמע' ביישומי M17 וקישור.", False, False),
        ("F4", "Hebrew", "עברית", "לעבור לעברית ולחזור על F1–F3.", "טקסט מימין לשמאל, לא חתוך.", False, False),
        ("F5", "Light and dark", "בהיר וכהה", "להחליף ערכת צבע.", "כל המסכים קריאים בשתיהן.", False, False),
        ("F6", "Home E.3 and Chats", "בית E.3 ושיחות", "לעבור על מסך הבית ועל השיחות.", "כמו ב-Preview 1 (Phase 25B).", False, False),
    ]),
    ("G", "Receive", "קליטה", [
        ("G1", "Analog FM receive", "קליטת FM אנלוגי", "להאזין לממסר/תחנה מוכרים.", "שמע תקין.", True, False),
        ("G2", "DMR receive", "קליטת DMR", "להאזין לשיחה בקבוצה מוכרת.", "שמע ותצוגת מזהה תקינים.", True, False),
        ("G3", "M17 receive", "קליטת M17", "לקלוט שידור M17 מתחנה משתפת פעולה.", "שמע ואות קריאה מוצגים.", False, False),
        ("G4", "Scan", "סריקה", "סריקה קצרה ועצירה.", "נעצרת כצפוי.", False, False),
    ]),
    ("H", "Transmit (licensed, own frequency)", "שידור (ברישיון, בתדר מותר)", [
        ("H1", "Analog TX into a dummy load", "שידור אנלוגי לעומס דמה", "PTT קצר בהספק נמוך לעומס דמה או לתחנה משתפת.",
         "משדר, מפסיק כשמשחררים. אין שידור תקוע.", True, True),
        ("H2", "DMR TX", "שידור DMR", "שידור קצר בקבוצה מותרת.", "התקבל בתחנה השנייה.", True, True),
        ("H3", "M17 voice TX", "שידור קול M17", "שידור קצר לתחנה משתפת.", "התקבל ופוענח.", False, True),
        ("H4", "Band limits", "גבולות תחום", "לנסות PTT בתדר שאסור לשדר בו (למשל 162.550 MHz).",
         "השידור נחסם; אין פליטה.", True, False),
        ("H5", "TX timeout", "קוצב זמן שידור", "להחזיק PTT מעבר לזמן המוגדר (לעומס דמה).", "השידור נעצר בזמן.", True, True),
    ]),
    ("I", "Messenger V2", "מסנג'ר V2", [
        ("I1", "Receive a message", "קבלת הודעה", "תחנה משתפת שולחת הודעה.", "מופיעה בשיחות.", False, False),
        ("I2", "Send a message", "שליחת הודעה", "לשלוח הודעה קצרה (שליחה ידנית בלבד).", "נשלחת פעם אחת; אין שליחה חוזרת אוטומטית.", False, True),
        ("I3", "Interrupted send not resent", "שליחה שנקטעה לא נשלחת שוב", "לכבות באמצע שליחה ולהדליק.", "לא נשלחת שוב מעצמה.", True, False),
        ("I4", "No automatic location", "אין שיתוף מיקום אוטומטי", "אחרי ההתקנה: לבדוק שיתוף מיקום.", "כבוי.", True, False),
    ]),
    ("J", "Audio Test (local, never transmits)", "בדיקת שמע (מקומית, ללא שידור)", [
        ("J1", "No RF during the test", "אין שידור בזמן הבדיקה", "מקלט שני על התדר; להריץ מד עוצמה, הקלטה והשמעה.",
         "המקלט השני לא שומע דבר; נורית שידור כבויה.", True, False),
        ("J2", "Level meter", "מד עוצמה", "OK 8 8, OK, לדבר.", "המד זז עם הקול.", False, False),
        ("J3", "Record original / 3200 / 1600", "הקלטה: מקורי / 3200 / 1600", "להקליט 3 שניות בכל מצב.", "ההקלטה נשמרת עד 8192 בתים.", False, False),
        ("J4", "Playback", "השמעה", "להשמיע כל הקלטה.", "נשמעת ברמקול, מובנת.", False, False),
        ("J5", "PTT stops the test", "PTT עוצר את הבדיקה", "בזמן הקלטה ללחוץ PTT (לעומס דמה).", "הבדיקה נעצרת, ההקלטה נמחקת, השידור הוא הרגיל.", True, True),
        ("J6", "Leaving wipes", "יציאה מוחקת", "לצאת באמצע הקלטה (Back ארוך).", "ההקלטה נמחקה; אין שמע תקוע.", False, False),
        ("J7", "Incoming call during the test", "שיחה נכנסת בזמן הבדיקה", "תחנה שנייה משדרת בזמן הבדיקה.", "הבדיקה נעצרת, השיחה נשמעת.", False, False),
    ]),
    ("K", "Device diagnostics (read only)", "אבחון המכשיר (קריאה בלבד)", [
        ("K1", "Screen", "המסך", "OK 8 9, לגלול.", "הערכים מוצגים; מחסנית ו-heap מעל הספים.", False, False),
        ("K2", "PC collection", "איסוף במחשב", "COLLECT_DIAGNOSTICS.bat, להקליד READ.", "דוח report.html נוצר; סוג HARDWARE.", False, False),
        ("K3", "Before and after", "לפני ואחרי", "איסוף לפני ואחרי שעת שימוש; COMPARE_DIAGNOSTICS.bat.", "אין ירידה חריגה במחסנית או ב-heap.", False, False),
        ("K4", "Settings unchanged", "ההגדרות לא השתנו", "אחרי האיסוף לבדוק הגדרות.", "זהות.", True, False),
    ]),
    ("L", "GPS, battery, crash reporting", "GPS, סוללה, דיווח קריסות", [
        ("L1", "GPS fix", "קליטת GPS", "בחוץ, 5 דקות.", "נקבע מיקום; לא נשלח לשום מקום.", False, False),
        ("L2", "Battery reading", "קריאת סוללה", "להשוות למד מתח.", "סטייה קטנה מ-0.2 V.", False, False),
        ("L3", "No crash record", "אין רישום קריסה", "מידע מכשיר > רישום קריסה.", "לא.", True, False),
    ]),
    ("M", "Endurance and restart", "עמידות והפעלה מחדש", [
        ("M1", "One hour on", "שעה פעילה", "שעה של קליטה ושימוש בתפריטים.", "אין תקיעה, אין הפעלה מחדש.", True, False),
        ("M2", "Ten restarts", "עשר הפעלות מחדש", "לכבות ולהדליק 10 פעמים.", "עולה בכל פעם; Remote TX כבוי; הגדרות נשמרו.", True, False),
        ("M3", "Diagnostics after", "אבחון בסוף", "איסוף אבחון אחרון ושמירת הדוחות.", "PASS או WARN מוסבר.", False, False),
        ("M4", "Return to stock (optional)", "חזרה לקושחה המקורית (רשות)", "רק אם הבעלים מחליט: שחזור R1 לפי RECOVERY_HE.md.",
         "המכשיר עובד עם הקושחה המקורית וההגדרות.", False, False),
    ]),
]
STOP = [
    "The radio does not boot, or boots into a loop: stop, do not retry the install, follow RECOVERY_HE.md (R1).",
    "Any unexpected transmission (TX light or a second receiver hears it) or a transmission that does not stop: switch off at once.",
    "Settings, channels or calibration changed: stop, do not write anything; compare with the backups.",
    "Smoke, heat, a smell, or a battery that swells: switch off and remove the battery.",
    "A FAIL in any test marked STOP.",
]
STOP_HE = [
    "המכשיר לא עולה או נתקע בלולאת הפעלה: לעצור, לא לנסות שוב להתקין, לפעול לפי RECOVERY_HE.md (R1).",
    "כל שידור לא צפוי (נורית שידור, או מקלט שני שומע) או שידור שלא נעצר: לכבות מיד.",
    "הגדרות, ערוצים או כיול השתנו: לעצור, לא לכתוב דבר, להשוות לגיבויים.",
    "עשן, חום, ריח או סוללה מתנפחת: לכבות ולהוציא את הסוללה.",
    "FAIL בכל בדיקה שמסומנת 'עצירה'.",
]


def plan_md() -> str:
    n = sum(len(t) for _, _, _, t in SECTIONS)
    out = ["# Phase 27B hardware validation plan: Preview 1 RC1", "",
           f"Plan version `{VERSION}`, {n} tests in sections A to M. Generated by `tools/phase27a/validation_plan.py` "
           "(the Hebrew checklist and the offline form come from the same source).", "",
           "**Status: NOT RUN.** Phase 27A ran no physical test. Every result below is to be filled in by the owner in "
           "Phase 27B, on the owner's radio, only after the owner decides to install. Results: PASS, FAIL or NOT TESTED; "
           "NOT TESTED is an honest answer. Tests marked TX transmit: only with a licence, on a frequency the owner may "
           "use, at low power, into a dummy load or to a cooperating station.", "",
           "## Stop conditions", ""] + [f"{i}. {s}" for i, s in enumerate(STOP, 1)] + [""]
    for sid, en, he, tests in SECTIONS:
        out += [f"## {sid}. {en}", "", "| ID | Test | Expected (summary) | Stop | TX | Result |", "|---|---|---|---|---|---|"]
        for tid, ten, the, steps, exp, stop, tx in tests:
            out.append(f"| {tid} | {ten} | {exp} | {'STOP' if stop else ''} | {'TX' if tx else ''} | NOT TESTED |")
        out.append("")
    out += ["## Evidence to keep", "", "- the filled form's JSON export (validation_form.html → Export JSON)",
            "- diagnostics reports before and after (tools/device-diagnostics results folder)",
            "- photos of the screens that failed", "- the SHA-256 of the installed image", ""]
    return "\n".join(out)


def checklist_md() -> str:
    out = ["<div dir=\"rtl\">", "", "# רשימת בדיקות לשלב 27B: Preview 1 RC1", "",
           f"גרסת התוכנית `{VERSION}`. להדפיס, למלא ביד: ✔ עבר (PASS), ✘ נכשל (FAIL), — לא נבדק (NOT TESTED).", "",
           "**שום בדיקה כאן לא בוצעה בשלב 27A.** הבדיקות מיועדות לבעלים, על המכשיר שלו, רק אחרי החלטה שלו להתקין. "
           "בדיקות שמסומנות 'שידור' – רק ברישיון, בתדר מותר, בהספק נמוך, לעומס דמה או לתחנה משתפת פעולה.", "",
           "## מתי עוצרים מיד", ""] + [f"{i}. {s}" for i, s in enumerate(STOP_HE, 1)] + [""]
    for sid, en, he, tests in SECTIONS:
        out += [f"## {sid}. {he}", "", "| מזהה | בדיקה | מה עושים | מה אמור לקרות | עצירה | שידור | עבר | נכשל | לא נבדק | הערות |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        for tid, ten, the, steps, exp, stop, tx in tests:
            out.append(f"| {tid} | {the} | {steps} | {exp} | {'עצירה' if stop else ''} | {'שידור' if tx else ''} | ☐ | ☐ | ☐ | |")
        out.append("")
    out += ["תאריך: ____________  חתימה: ____________", "", "</div>", ""]
    return "\n".join(out)


def form_html() -> str:
    data = json.dumps({"version": VERSION, "sections": [
        {"id": s, "en": en, "he": he, "tests": [{"id": t[0], "en": t[1], "he": t[2], "steps": t[3], "expect": t[4],
                                                 "stop": t[5], "tx": t[6]} for t in tests]}
        for s, en, he, tests in SECTIONS], "stop_he": STOP_HE}, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><title>טופס בדיקות 27B – Preview 1 RC1</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{{font-family:system-ui,"Segoe UI",Arial,sans-serif;margin:0 auto;max-width:1100px;padding:16px;color:#16181d}}
h1{{font-size:22px}} h2{{font-size:18px;margin-top:28px;border-bottom:2px solid #16181d}}
table{{width:100%;border-collapse:collapse;font-size:14px}} td,th{{border:1px solid #bbb;padding:6px;vertical-align:top}}
th{{background:#eef0f3}} .stop{{color:#b00020;font-weight:bold}} .tx{{color:#8a4b00;font-weight:bold}}
textarea{{width:100%;min-height:34px;font:inherit}} .warn{{background:#fff4e5;border:1px solid #f0b060;padding:10px}}
.bar{{position:sticky;top:0;background:#fff;padding:8px 0;border-bottom:1px solid #ddd;display:flex;gap:8px;flex-wrap:wrap;align-items:center}}
button{{font-size:15px;padding:6px 12px}} #sum{{margin-inline-start:auto;font-weight:bold}}
@media print{{.bar{{display:none}}}}
</style></head><body>
<h1>טופס בדיקות שלב 27B – M17Link Preview 1 RC1</h1>
<p class="warn">הטופס עובד בלי רשת ולא שולח דבר. התוצאות נשמרות רק כשלוחצים "ייצוא JSON". שום בדיקה לא בוצעה בשלב 27A.
בדיקות "שידור" – רק ברישיון, בתדר מותר, בהספק נמוך, לעומס דמה או לתחנה משתפת פעולה.</p>
<div class="bar">
<label>בודק <input id="who"></label> <label>תאריך <input id="when" type="date"></label>
<label>SHA-256 של הקושחה <input id="sha" size="30" dir="ltr"></label>
<button id="exp">ייצוא JSON</button> <label><input type="file" id="imp" accept=".json"> ייבוא</label>
<span id="sum"></span></div>
<h2>מתי עוצרים מיד</h2><ol id="stops"></ol>
<div id="f"></div>
<script>
const P = {data};
const R = {{}};
const $ = id => document.getElementById(id);
P.stop_he.forEach(s => {{ const li = document.createElement("li"); li.textContent = s; $("stops").appendChild(li); }});
function cell(tr, text, cls) {{ const td = document.createElement("td"); td.textContent = text; if (cls) td.className = cls; tr.appendChild(td); return td; }}
P.sections.forEach(s => {{
  const h = document.createElement("h2"); h.textContent = s.id + ". " + s.he; $("f").appendChild(h);
  const t = document.createElement("table");
  t.innerHTML = "<tr><th>מזהה</th><th>בדיקה</th><th>מה עושים</th><th>מה אמור לקרות</th><th>תוצאה</th><th>הערות</th></tr>";
  s.tests.forEach(x => {{
    R[x.id] = {{result: "NOT TESTED", note: ""}};
    const tr = document.createElement("tr");
    cell(tr, x.id);
    const n = cell(tr, x.he);
    if (x.stop) {{ const b = document.createElement("div"); b.className = "stop"; b.textContent = "עצירה בכישלון"; n.appendChild(b); }}
    if (x.tx) {{ const b = document.createElement("div"); b.className = "tx"; b.textContent = "משדר"; n.appendChild(b); }}
    cell(tr, x.steps); cell(tr, x.expect);
    const td = document.createElement("td"), sel = document.createElement("select");
    sel.id = "r-" + x.id;
    ["NOT TESTED", "PASS", "FAIL"].forEach(v => {{ const o = document.createElement("option"); o.value = v;
      o.textContent = {{"NOT TESTED": "לא נבדק", "PASS": "עבר", "FAIL": "נכשל"}}[v]; sel.appendChild(o); }});
    sel.onchange = () => {{ R[x.id].result = sel.value; sum(); if (sel.value == "FAIL" && x.stop) alert(x.id + ": בדיקת עצירה נכשלה. לעצור את שלב 27B ולפעול לפי מסמך השחזור."); }};
    td.appendChild(sel); tr.appendChild(td);
    const tn = document.createElement("td"), ta = document.createElement("textarea"); ta.id = "n-" + x.id;
    ta.oninput = () => R[x.id].note = ta.value; tn.appendChild(ta); tr.appendChild(tn);
    t.appendChild(tr); }});
  $("f").appendChild(t); }});
function sum() {{
  const v = Object.values(R), c = k => v.filter(r => r.result == k).length;
  $("sum").textContent = "עבר " + c("PASS") + " · נכשל " + c("FAIL") + " · לא נבדק " + c("NOT TESTED");
}}
$("exp").onclick = () => {{
  const o = {{plan: P.version, evidence: "HARDWARE (owner-entered)", tester: $("who").value, date: $("when").value,
    image_sha256: $("sha").value, exported: new Date().toISOString(), results: R}};
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(o, null, 1)], {{type: "application/json"}}));
  a.download = "phase27b_results_" + ($("when").value || "undated") + ".json"; a.click();
}};
$("imp").onchange = e => {{
  const f = e.target.files[0]; if (!f) return;
  f.text().then(t => {{ const o = JSON.parse(t);
    if (o.plan != P.version) alert("גרסת תוכנית אחרת: " + o.plan);
    $("who").value = o.tester || ""; $("when").value = o.date || ""; $("sha").value = o.image_sha256 || "";
    Object.entries(o.results || {{}}).forEach(([k, r]) => {{ if (!R[k]) return; R[k] = r;
      $("r-" + k).value = r.result; $("n-" + k).value = r.note || ""; }}); sum(); }});
}};
sum();
</script></body></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    files = {PLAN: plan_md(), CHECK: checklist_md(), FORM: form_html()}
    if a.check:
        bad = [p for p, t in files.items() if not p.is_file() or p.read_text(encoding="utf-8") != t]
        for p in bad:
            print(f"differs: {p.relative_to(ROOT)}")
        return 1 if bad else 0
    for p, t in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t, encoding="utf-8")
    print(f"{sum(len(t) for *_, t in SECTIONS)} tests; wrote {', '.join(str(p.relative_to(ROOT)) for p in files)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
