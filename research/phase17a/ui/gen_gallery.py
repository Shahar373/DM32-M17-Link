#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate docs/phase17a/ui-concepts/index.html: offline, non-functional UI concepts (Phase 17A research).

Every card says CONCEPT - NOT IMPLEMENTED. No key bytes appear anywhere; key labels are fictional ("NET-A").
Wording rules: never claim the sender is verified, the content is authentic, or the key is "correct" -
AES-CTR alone provides none of these.
"""
import html
from pathlib import Path

OUT = Path(__file__).resolve().parents[3] / "docs" / "phase17a" / "ui-concepts" / "index.html"

# ---- radio screens: (id, title_en, title_he, en_lines, he_lines, note) -----------------------------------------
# a line: (kind, text, right) kind in: hdr (title row), txt, sel (selected row), row, warn, sep
RADIO = [
    ("r1", "Home screen with security status", "מסך בית עם מצב הגנה",
     [("hdr", "M17  433.475", ""), ("txt", "SHAHAR  > ALL", ""), ("sep", "", ""),
      ("txt", "Protection: ON", "[P]"), ("txt", "Key: NET-A", ""), ("txt", "Content only.", ""),
      ("txt", "Callsigns stay visible", ""), ("sep", "", ""), ("sel", "Messages", "2"), ("row", "Stations heard", "5")],
     [("hdr", "M17  433.475", ""), ("txt", "SHAHAR  < ALL", ""), ("sep", "", ""),
      ("txt", "הגנה: פעילה", "[P]"), ("txt", "מפתח: NET-A", ""), ("txt", "תוכן בלבד.", ""),
      ("txt", "אותות קריאה גלויים", ""), ("sep", "", ""), ("sel", "הודעות", "2"), ("row", "תחנות שנשמעו", "5")],
     "The status names what is hidden (content) and what is not (callsigns). [P] is a text marker, not a colour."),
    ("r2", "Unprotected mode", "מצב לא מוגן",
     [("hdr", "M17  433.475", ""), ("txt", "SHAHAR  > ALL", ""), ("sep", "", ""),
      ("txt", "Protection: OFF", "[ ]"), ("txt", "Messages are sent", ""), ("txt", "in clear, as today", ""),
      ("sep", "", ""), ("sel", "Messages", ""), ("row", "Protection", "Off")],
     [("hdr", "M17  433.475", ""), ("txt", "SHAHAR  < ALL", ""), ("sep", "", ""),
      ("txt", "הגנה: כבויה", "[ ]"), ("txt", "הודעות נשלחות", ""), ("txt", "גלויות, כמו היום", ""),
      ("sep", "", ""), ("sel", "הודעות", ""), ("row", "הגנה", "כבויה")],
     "Default state. Existing unencrypted behaviour is unchanged."),
    ("r3", "Protected-mode indication while composing", "סימון מצב מוגן בכתיבה",
     [("hdr", "New message", ""), ("txt", "To: ALL", ""), ("txt", "Meet at 18:00_", ""), ("sep", "", ""),
      ("txt", "[P] Content protected", ""), ("txt", "Sender is not", ""), ("txt", "verified by this", ""),
      ("sep", "", ""), ("sel", "Send protected", "")],
     [("hdr", "הודעה חדשה", ""), ("txt", "אל: ALL", ""), ("txt", "נפגש ב-18:00_", ""), ("sep", "", ""),
      ("txt", "[P] התוכן מוגן", ""), ("txt", "זהות השולח אינה", ""), ("txt", "מאומתת", ""),
      ("sep", "", ""), ("sel", "שלח מוגן", "")],
     "Honest scope statement on the compose screen: confidentiality only."),
    ("r4", "Missing key warning", "אזהרה: אין מפתח",
     [("hdr", "Protection", ""), ("warn", "No network key", "!"), ("txt", "Protected messages", ""),
      ("txt", "cannot be sent or", ""), ("txt", "read on this radio.", ""), ("sep", "", ""),
      ("txt", "Nothing is sent in", ""), ("txt", "clear by itself.", ""), ("sel", "Send unprotected...", ""),
      ("row", "Cancel", "")],
     [("hdr", "הגנה", ""), ("warn", "אין מפתח רשת", "!"), ("txt", "לא ניתן לשלוח או", ""),
      ("txt", "לקרוא הודעות מוגנות", ""), ("txt", "במכשיר זה.", ""), ("sep", "", ""),
      ("txt", "שום דבר לא נשלח", ""), ("txt", "גלוי מעצמו.", ""), ("sel", "שלח לא מוגן...", ""),
      ("row", "ביטול", "")],
     "No silent fallback to cleartext: sending unprotected is a separate, explicit choice with a second confirmation."),
    ("r5", "Unsupported configuration", "תצורה לא נתמכת",
     [("hdr", "Protection", ""), ("warn", "Not available", "!"), ("txt", "Protected TX is", ""),
      ("txt", "blocked: counter", ""), ("txt", "state was restored", ""), ("txt", "from a backup.", ""),
      ("sep", "", ""), ("txt", "Re-key in Studio.", ""), ("sel", "OK", "")],
     [("hdr", "הגנה", ""), ("warn", "לא זמין", "!"), ("txt", "שליחה מוגנת חסומה:", ""),
      ("txt", "מצב המונה שוחזר", ""), ("txt", "מגיבוי.", ""), ("sep", "", ""),
      ("txt", "יש להחליף מפתח", ""), ("txt", "ב-Studio.", ""), ("sel", "אישור", "")],
     "Example of a refusal that protects counter uniqueness (SECURITY_LIMITATIONS L9)."),
    ("r6", "Generic protected-message indicator (inbox)", "סימון הודעה מוגנת (תיבת דואר)",
     [("hdr", "Messages", ""), ("sel", "[P] 4X1AB  12:04", ""), ("txt", " Meet at 18:00", ""),
      ("row", "    4X5CD  11:50", ""), ("txt", " QSY 145.500", ""), ("row", "[P] 4X7EF  11:31", ""),
      ("txt", " Protected content", ""), ("txt", " not readable here", ""), ("txt", " (no key, or other)", "")],
     [("hdr", "הודעות", ""), ("sel", "[P] 4X1AB  12:04", ""), ("txt", " נפגש ב-18:00", ""),
      ("row", "    4X5CD  11:50", ""), ("txt", " QSY 145.500", ""), ("row", "[P] 4X7EF  11:31", ""),
      ("txt", " תוכן מוגן שאינו", ""), ("txt", " קריא כאן (אין מפתח", ""), ("txt", " או מפתח אחר)", "")],
     "[P] means 'arrived protected', never 'verified'. An unreadable item does not claim the key is wrong: CTR cannot tell."),
]

# ---- Studio panels: (id, title_en, title_he, rows_en, rows_he, note) -------------------------------------------
STUDIO = [
    ("s1", "Network Encryption overview", "סקירת הצפנת רשת",
     [("Network protection", "Off (default)"), ("Algorithm", "AES-256-CTR (confidentiality only)"),
      ("Key", "NET-A, created 2027-01-10, key bytes never shown"), ("Radios with this key", "3 of 4"),
      ("What it does", "Hides message text and location contents on the air"),
      ("What it does not do", "Verify senders, detect changes, stop replays, hide callsigns or timing")],
     [("הגנת רשת", "כבויה (ברירת מחדל)"), ("אלגוריתם", "AES-256-CTR (סודיות בלבד)"),
      ("מפתח", "NET-A, נוצר 2027-01-10, הבתים לעולם אינם מוצגים"), ("מכשירים עם מפתח זה", "3 מתוך 4"),
      ("מה זה עושה", "מסתיר טקסט ותוכן מיקום באוויר"),
      ("מה זה לא עושה", "לא מאמת שולח, לא מגלה שינוי, לא מונע שידור חוזר, לא מסתיר אותות קריאה ותזמון")]),
    ("s2", "Security status", "מצב אבטחה",
     [("4X1AB (DM-32UV)", "[P] key NET-A · counter reserved · OK"), ("4X5CD (DM-32UV)", "[P] key NET-A · OK"),
      ("4X7EF (DM-32UV)", "! no key"), ("Home Station", "[P] key NET-A (receive only)"),
      ("Note", "Status is what each device reports; Studio cannot read keys back")],
     [("4X1AB (DM-32UV)", "[P] מפתח NET-A · מונה שמור · תקין"), ("4X5CD (DM-32UV)", "[P] מפתח NET-A · תקין"),
      ("4X7EF (DM-32UV)", "! אין מפתח"), ("תחנת בית", "[P] מפתח NET-A (קליטה בלבד)"),
      ("הערה", "המצב הוא מה שהמכשיר מדווח; Studio אינו קורא מפתחות חזרה")]),
    ("s3", "Key administration overview", "ניהול מפתח",
     [("Current key", "NET-A (label only)"), ("Generate new key", "[ Generate... ] on this PC, from the OS random source"),
      ("Load into a radio", "[ Load via cable... ] needs confirmation on the radio"),
      ("Replace key (all radios)", "[ Start re-key... ]"), ("Export encrypted key file", "[ Export... ] passphrase required"),
      ("Never", "copy to clipboard · show as QR · include in codeplug or diagnostics")],
     [("מפתח נוכחי", "NET-A (תווית בלבד)"), ("יצירת מפתח חדש", "[ צור... ] במחשב זה, ממקור אקראי של מערכת ההפעלה"),
      ("טעינה למכשיר", "[ טען בכבל... ] דורש אישור במכשיר"),
      ("החלפת מפתח (כל המכשירים)", "[ התחל החלפה... ]"), ("ייצוא קובץ מפתח מוצפן", "[ ייצא... ] נדרשת סיסמה"),
      ("לעולם לא", "העתקה ללוח · הצגה כ-QR · הכללה בקודפלאג או באבחון")]),
    ("s4", "Missing configuration", "תצורה חסרה",
     [("!", "No network key exists yet"), ("Effect", "All messages are sent and received unprotected, as today"),
      ("Next step", "[ Generate key... ]  (owner / administrator only)")],
     [("!", "עדיין לא קיים מפתח רשת"), ("השפעה", "כל ההודעות נשלחות ומתקבלות לא מוגנות, כמו היום"),
      ("השלב הבא", "[ צור מפתח... ]  (בעלים / מנהל בלבד)")]),
    ("s5", "Disabled state", "מצב מושבת",
     [("Network protection", "Disabled by the administrator"), ("Radios", "Send unprotected; still show [P] items they can read"),
      ("Key", "Kept for receiving until retired"), ("Reason recorded", "Regulatory confirmation pending")],
     [("הגנת רשת", "הושבתה על ידי המנהל"), ("מכשירים", "שולחים לא מוגן; ממשיכים להציג פריטי [P] שהם יכולים לקרוא"),
      ("מפתח", "נשמר לקליטה עד שיפרוש"), ("סיבה שנרשמה", "ממתין לאישור רגולטורי")]),
    ("s6", "Configuration error", "שגיאת תצורה",
     [("!", "4X1AB reports: counter state restored from a backup"),
      ("Effect", "Protected TX blocked on 4X1AB to prevent keystream reuse"),
      ("Fix", "[ Re-enrol 4X1AB ] (new sender prefix) or [ Re-key network ]")],
     [("!", "4X1AB מדווח: מצב המונה שוחזר מגיבוי"),
      ("השפעה", "שליחה מוגנת חסומה ב-4X1AB כדי למנוע שימוש חוזר ברצף המפתח"),
      ("תיקון", "[ רישום מחדש של 4X1AB ] (קידומת שולח חדשה) או [ החלפת מפתח לרשת ]")]),
    ("s7", "Device compatibility warning", "אזהרת תאימות מכשיר",
     [("!", "4X9GH runs firmware without protection support"),
      ("Effect", "It shows protected messages as unknown data; it can still send and receive unprotected"),
      ("Third-party M17 radios", "See protected items as unknown RAW packets, never as text")],
     [("!", "4X9GH מריץ קושחה ללא תמיכה בהגנה"),
      ("השפעה", "מציג הודעות מוגנות כמידע לא מוכר; עדיין שולח ומקבל לא מוגן"),
      ("מכשירי M17 של צד שלישי", "רואים פריטים מוגנים כחבילות RAW לא מוכרות, לעולם לא כטקסט")]),
]


def radio_screen(lines, rtl):
    out = [f'<div class="radio" dir="{"rtl" if rtl else "ltr"}">',
           '<div class="bar"><span>IDLE</span><span>M17</span><span class="batt">84%</span></div>']
    for kind, text, right in lines:
        if kind == "sep":
            out.append('<div class="sep"></div>')
            continue
        r = f'<span class="r">{html.escape(right)}</span>' if right else ""
        out.append(f'<div class="ln {kind}"><span>{html.escape(text)}</span>{r}</div>')
    out.append('<div class="soft"><span>{}</span><span>{}</span></div>'.format(
        *(("חזור", "תפריט") if rtl else ("Menu", "Back"))))
    out.append("</div>")
    return "\n".join(out)


def studio_panel(title, rows, rtl):
    t = [f'<div class="studio" dir="{"rtl" if rtl else "ltr"}"><div class="st-title">{html.escape(title)}</div><table>']
    for k, v in rows:
        cls = ' class="warn"' if k == "!" else ""
        t.append(f"<tr{cls}><th>{html.escape(k)}</th><td>{html.escape(v)}</td></tr>")
    t.append("</table></div>")
    return "\n".join(t)


CSS = """
:root{--bg:#f6f6f4;--card:#fff;--ink:#191919;--ink2:#555;--line:#d9d9d6;--accent:#257de0;--warn:#b5121b}
@media (prefers-color-scheme: dark){:root{--bg:#141414;--card:#1f1f1f;--ink:#efefef;--ink2:#a8a8a8;--line:#3a3a3a;--accent:#338ced;--warn:#ff6b6b}}
*{box-sizing:border-box} body{margin:0;font:15px/1.45 system-ui,-apple-system,"Segoe UI",Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{padding:24px 28px;border-bottom:1px solid var(--line)} h1{margin:0 0 6px;font-size:22px} h2{font-size:18px;margin:28px 28px 8px}
.banner{display:inline-block;background:var(--warn);color:#fff;font-weight:700;padding:4px 10px;border-radius:4px;letter-spacing:.04em}
.intro{max-width:980px;color:var(--ink2)} .grid{display:flex;flex-wrap:wrap;gap:18px;padding:8px 28px 28px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px;max-width:560px}
.card h3{margin:0 0 4px;font-size:15px} .card .tag{font-size:11px;font-weight:700;color:var(--warn);letter-spacing:.05em}
.pair{display:flex;gap:14px;flex-wrap:wrap;margin-top:8px} .note{font-size:13px;color:var(--ink2);margin-top:8px;max-width:520px}
.radio{width:240px;height:320px;background:#000;color:#fff;font:15px/20px "DejaVu Sans Mono",Consolas,monospace;position:relative;overflow:hidden;border:6px solid #2b2b2b;border-radius:6px}
.radio .bar{background:#d8d8d8;color:#000;display:flex;justify-content:space-between;padding:0 6px;font-weight:700}
.radio .ln{display:flex;justify-content:space-between;padding:0 4px;white-space:nowrap}
.radio .hdr{justify-content:center;border-bottom:1px solid #fff;font-weight:700}
.radio .sel{background:#2a64c9} .radio .warn{color:#ffd23f;font-weight:700}
.radio .sep{border-top:1px solid #fff;margin:2px 0}
.radio .soft{position:absolute;bottom:0;left:0;right:0;background:#3a3a3a;color:#ccc;display:flex;justify-content:space-between;padding:0 6px}
.studio{width:520px;border:1px solid var(--line);border-radius:6px;overflow:hidden;background:var(--card)}
.st-title{background:#2d3640;color:#fff;padding:6px 10px;font-weight:600}
.studio table{border-collapse:collapse;width:100%} .studio th,.studio td{text-align:start;padding:6px 10px;border-top:1px solid var(--line);vertical-align:top;font-size:13px}
.studio th{width:34%;color:var(--ink2);font-weight:600} .studio tr.warn th,.studio tr.warn td{color:var(--warn);font-weight:700}
footer{padding:18px 28px;color:var(--ink2);font-size:13px;border-top:1px solid var(--line)}
"""


def main():
    parts = [f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Phase 17A UI concepts: CONCEPT - NOT IMPLEMENTED</title><style>{CSS}</style></head><body>
<header><span class="banner">CONCEPT — NOT IMPLEMENTED</span>
<h1>M17Link Phase 17A: network protection UI concepts</h1>
<p class="intro">Non-functional mockups for owner review. Nothing here exists in the firmware, the simulator or Studio.
No real key is shown; "NET-A" is a fictional label. Wording rule: these screens never say that a sender is verified,
that content is authentic, or that a key is "correct", because AES-256-CTR alone provides none of these. Radio
screens use the 240×320 display and the look of the existing uiSim captures (docs/ui-ux/firmware). [P] marks content
that arrived protected; it is a text marker so that meaning never depends on colour.</p></header>
<h2>Radio (DM-32UV, 240×320), English and Hebrew</h2><div class="grid">"""]
    for rid, ten, the, en, he, note in RADIO:
        parts.append(f'<div class="card" id="{rid}"><div class="tag">CONCEPT — NOT IMPLEMENTED · {rid}</div>'
                     f'<h3>{html.escape(ten)} / <span dir="rtl">{html.escape(the)}</span></h3><div class="pair">'
                     f'{radio_screen(en, False)}{radio_screen(he, True)}</div><div class="note">{html.escape(note)}</div></div>')
    parts.append('</div><h2>Studio (desktop), English and Hebrew</h2><div class="grid">')
    for sid, ten, the, en, he in STUDIO:
        parts.append(f'<div class="card" id="{sid}"><div class="tag">CONCEPT — NOT IMPLEMENTED · {sid}</div>'
                     f'<h3>{html.escape(ten)} / <span dir="rtl">{html.escape(the)}</span></h3>'
                     f'{studio_panel(ten, en, False)}<div style="height:10px"></div>{studio_panel(the, he, True)}</div>')
    parts.append("""</div><footer>Generated by research/phase17a/ui/gen_gallery.py. Offline: no scripts, fonts or images
are loaded from the network. See docs/phase17a/UX_CONCEPTS.md for the rules behind each screen.</footer></body></html>""")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
