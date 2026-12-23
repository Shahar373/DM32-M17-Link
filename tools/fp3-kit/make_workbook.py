#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Make docs/fp3-kit/ACCEPTANCE_WORKBOOK_HE.xlsx, the hardware acceptance workbook of FP3 RC1 (Hebrew). Needs openpyxl.

It only lists tests and counts what the operator typed. Every test starts as "not tested" or "blocked"; no result is ever filled in here.
"""
import pathlib
import sys

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

OUT = pathlib.Path(__file__).resolve().parents[2] / "docs" / "fp3-kit" / "ACCEPTANCE_WORKBOOK_HE.xlsx"
PASS, FAIL, OPEN, BLOCKED, NA = "עבר", "נכשל", "לא נבדק", "חסום", "לא רלוונטי"
RESULTS = [PASS, FAIL, OPEN, BLOCKED, NA]
AREAS = ["התקנה", "הדלקה", "ניהול ערוצים", "העדפות נשמרות", "ממשק עברי", "M17 רגיל", "קול 3200 ו-1600", "IMBE HD LIVE", "HD DATA", "טקסט ואישורי מסירה",
         "GPS וטלמטריה", "טלמטריה חוזרת מה-Gateway", "Telegram", "חיבור USB מחדש", "אתחול והתאוששות", "קליטה עצמאית ב-RSP1B"]
IN, RD, ST, VO, HL, HD, TX, GP, GW, TG, US, RB, SD = AREAS[0], *AREAS[1:3], *AREAS[6:16]
KP, HE, MS = AREAS[3], AREAS[4], AREAS[5]
GEN = "מחולל אותות בכבל עם מנחת, ואישור נפרד לו. עדיין אין כזה"
TXHD = "קושחה שמשדרת HD. הקושחה הנוכחית של HD היא קליטה בלבד"
STOP = "עצירה"
# area, what to do, expected, stop?, applies to (A, B, AB or PC), needs before, blocked?
OFF = [
    (IN, "‏identify למכשיר, מתוך הערכה", "‏IDENTIFIED, בלי אזהרת NOT approved", 1, "AB", "שתי קריאות", 0),
    (IN, "‏prepare, ‏rehearse, ‏ready", "‏PREPARED, ‏REHEARSAL PASS, ‏OFFLINE GO", 1, "AB", "ערכה מאושרת", 0),
    (IN, "‏connected לפני הצריבה", "‏CONNECTED GO. ב-A: המכשיר מכיל FP2. ב-B: קושחת המקור", 1, "AB", "קריאת now", 0),
    (IN, "‏readback אחרי הצריבה, לפני הדלקה", "‏READBACK PASS, כולל זיכרון הנתונים", 1, "AB", "אישור התקנה", 0),
    (RD, "הדלקה ראשונה, עומס דמה מחובר", "מסך הבית, בלי אתחול חוזר", 1, "AB", "‏READBACK PASS", 0),
    (RD, "‏version ו-diag בכלי האבחון", "הגרסה של הערכה; flash,‏ cal ו-rf כמו ש-identify הציג", 1, "AB", "", 0),
    (RD, "מצב התחלתי בתפריט", "חסימת שידור כמתוכנן; שיתוף מיקום וסוללה, TX מהמחשב ו-TX מרחוק כבויים; HD במצב \"M17 רגיל\"", 1, "AB", "", 0),
    (RD, "חמש הדלקות קרות", "עולה בכל פעם, ואותו מצב התחלתי", 1, "AB", "", 0),
    (ST, "להשוות ערוצים, אזורים ואנשי קשר למה שהיה", "זהים", 1, "AB", "קובץ CPS מלפני ההתקנה", 0),
    (ST, "ליצור שלושה ערוצי ניסיון ולערוך אחד", "נשמרים אחרי כיבוי והדלקה", 0, "AB", "", 0),
    (ST, "לנסות למחוק ערוץ פעיל, ערוץ שבאזור וערוץ של האזנה כפולה", "סירוב בכל פעם, עם הסיבה הנכונה", 1, "AB", "", 0),
    (ST, "למחוק ערוץ ניסיון שאינו בשימוש, להדליק מחדש", "רק הוא נעלם", 1, "AB", "", 0),
    (ST, "להסיר ערוץ מאזור, למחוק אזור ריק", "מתבצע. האזור הפעיל לא נמחק", 0, "AB", "", 0),
    (KP, "לשנות תפקיד, Gateway ומרווחי דיווח, לחכות 5 שניות, לכבות ולהדליק", "הכול נשמר. השיתוף וה-TX מהמחשב ומרחוק כבויים", 1, "AB", "", 0),
    (KP, "לשנות הגדרה ולכבות תוך שנייה, 5 פעמים", "הערך הישן או החדש, אף פעם לא ערך שלישי", 1, "AB", "", 0),
    (HE, "לעבור על התפריטים, ההודעות ומסכי HD בעברית", "קריא, מימין לשמאל, מספרים ואותיות לועזיות בסדר הנכון", 0, "AB", "", 0),
    (HE, "להקליד הודעה ואות קריאה בעברית ובאנגלית", "כל מקש פעם אחת; אות קריאה חלקי מסומן כלא תקין", 0, "AB", "", 0),
    (HE, "לעבור לאנגלית ובחזרה", "השפה נשמרת אחרי הדלקה", 0, "AB", "", 0),
    (VO, "בדיקת שמע פנימית: Codec 2 ב-3200 וב-1600", "שני הקצבים נשמעים. לא יוצא שידור", 0, "AB", "", 0),
    (HL, "בדיקה עצמית של HD, שלוש פעמים", "עוברת. ‏hdt.crc שווה לערך שבמסמכי הקושחה הסופית", 1, "AB", "קושחת FP3 סופית", 0),
    (HL, "זמני המקודד והמפענח אחרי הבדיקה העצמית", "הארוך ביותר קטן מ-10 מילישניות", 1, "AB", "קושחת FP3 סופית", 0),
    (GP, "נעילת GPS בחוץ, ומצב סוללה", "מיקום סביר, הסוללה תואמת למד", 0, "AB", "", 0),
    (TX, "לכתוב טיוטה ולצאת מהמסך", "דבר לא נשלח ולא מסומן \"נמסר\"", 0, "AB", "", 0),
    (GW, "‏Gateway במצב סימולציה במחשב: סטטוס, מיקום ומרחק", "ערכים עם גיל הנתון; \"לא ידוע\" כשאין נתון", 0, "PC", "מחשב בלבד", 0),
    (TG, "‏Gateway במצב סימולציה: הודעה ומיקום ל-Telegram מדומה", "מופיעים פעם אחת במסך Telegram. דבר לא יוצא לרשת", 1, "PC", "מחשב בלבד", 0),
    (HD, "דף HD DATA בסימולציה: טקסט, מיקום, קובץ שנקטע", "מוצג פעם אחת, מסומן כסימולציה; הקובץ מושלם בניסיון השני", 0, "PC", "מחשב בלבד", 0),
    (US, "כבל מחובר, TX מהמחשב כבוי: לנתק ולחבר 10 פעמים", "המחשב מתחבר שוב לבד; המכשיר לא מאתחל", 0, "AB", "", 0),
    (RB, "‏tasks ו-watchdog אחרי שעה במנוחה, ואז crash show", "אין קריסה; אף משימה לא מתחת לרצפה שלה", 1, "AB", "", 0),
    (RB, "להוציא סוללה בזמן שהמכשיר במסך הבית", "עולה רגיל, הערוצים שלמים", 0, "AB", "", 0),
    (RB, "רשות: R2 ב-A וחזרה ל-FP3", "‏RESTORE PASS, ‏FP2 עולה, ואז READBACK PASS", 0, "A", "אישור לשתי צריבות נוספות", 0),
    (SD, "קובץ IQ סינתטי ב-m17link_sdr, עם HD ובלי", "מפוענח כמו בתוצאות הבדיקה של הקושחה", 0, "PC", "מחשב בלבד", 0),
]
RX = [
    (RD, "שעה בהאזנה על ערוץ ריק", "אין אתחול, אין שיחה מדומה, אין הודעה", 1, "AB", "", 0),
    (MS, "לקלוט תעבורת M17 שכבר קיימת באוויר, אם יש", "אות קריאה ותוכן נכונים", 0, "AB", "אין תעבורה: לא נבדק", 0),
    (MS, "‏FM ו-DMR: האזנה לתחנות קיימות", "כמו ב-FP2", 0, "AB", "", 0),
    (VO, "‏M17 קולי 3200 ו-1600 מאות מוקלט", "הקול ברור, הקצב מזוהה נכון", 0, "AB", GEN, 1),
    (HL, "שיחת HD אחת של 10 שניות, אות חזק", "אות קריאה נכון, דיבור ברור, hd.bad=0", 1, "AB", GEN, 1),
    (HL, "כניסה באמצע שיחה, ו-20 סופי שיחה בניתוק האות", "הקול מתחיל; אין בלוק שמע שנזרק", 0, "AB", GEN, 1),
    (HL, "הורדת עוצמה בצעדים של 1 dB, במקביל ל-RSP1B", "עד 2 dB מהסימולציה", 0, "AB", GEN, 1),
    (HD, "בכל קצב: טקסט, טקסט בעברית, מיקום, טלמטריה", "כל אחד מופיע פעם אחת, מדויק", 1, "AB", GEN, 1),
    (HD, "קובץ שנקטע באמצע ונשלח שוב תוך 120 שניות", "מושלם בניסיון השני. מוצג \"נקלט\", לא \"נמסר\"", 0, "AB", GEN, 1),
    (HD, "‏M17, קול HD, נתוני HD והודעה ברצף; מעבר ערוץ באמצע", "הכול נקלט, אין רעש ביניהם", 1, "AB", GEN, 1),
    (TX, "הודעת M17 בעברית ובאנגלית מאות מוקלט", "הטקסט מדויק, פעם אחת. לא יוצא אישור", 1, "AB", GEN, 1),
    (GP, "‏GPS: מסלול הליכה של 10 דקות, שיתוף כבוי", "המיקום מתעדכן ומד השידור לא זז", 0, "AB", "", 0),
    (GW, "מכשיר על ה-Gateway, ‏tx_enabled = false", "ה-Gateway מציג את המכשיר ומסרב לשלוח", 1, "AB", "", 0),
    (TG, "הודעת M17 שנקלטה עוברת ל-Telegram מדומה", "פעם אחת. שום דבר של HD לא עובר", 1, "AB", GEN, 1),
    (US, "לנתק את הכבל בזמן קליטה ולחבר", "הקליטה במכשיר נמשכת; המחשב חוזר בלי כפילויות", 0, "AB", "", 0),
    (RB, "להפעיל מחדש את ה-Gateway בזמן שהמכשיר מחובר", "חוזר לבד; TX נשאר כבוי", 1, "AB", "", 0),
    (SD, "‏RSP1B על אנטנת קליטה או עומס, 15 דקות, המכשירים כבויים", "רישום רעש הרקע. אין אות בתדר הבדיקה", 0, "PC", "לא מחברים RSP1B למכשיר", 0),
    (SD, "אות HD מוקלט ב-RSP1B, עם ‎--hd", "אותו תוכן שהמכשיר קלט", 0, "PC", GEN, 1),
]
LINK = "עומסי דמה, 60 dB לפחות בין המכשירים ול-RSP1B"
TXS = [
    (RD, "חסימת שידור פעילה: PTT ב-FM, ב-DMR וב-M17, והודעה. ‏RSP1B צופה", "הכול נדחה. אין הספק ואין גל נושא", 1, "AB", "עומס דמה ומד הספק", 0),
    (RD, "חסימה פעילה, 15 דקות; ואז חסימה כבויה, 15 דקות בלי לגעת", "אין שידור יזום", 1, "AB", "עומס דמה ומד הספק", 0),
    (KP, "חסימה פעילה, כיבוי והדלקה, ואז PTT", "החסימה נשארת, והשידור נדחה", 1, "AB", "עומס דמה ומד הספק", 0),
    (MS, "‏PTT קולי ב-M17, הספק נמוך", "משדר רק בזמן הלחיצה; התדר וההספק נכונים", 1, "AB", LINK, 0),
    (MS, "20 שיחות ו-20 הודעות לכל כיוון", "הכול נקלט", 1, "AB", LINK, 0),
    (MS, "ללחוץ ולשחרר PTT בזמן שהשני מדבר, 10 פעמים", "משדר שוב תוך 10 שניות, בלי הדלקה מחדש", 1, "AB", LINK, 0),
    (VO, "30 שניות קול ב-3200 לכל כיוון", "ברור, ונגמר נקי", 0, "AB", LINK, 0),
    (VO, "30 שניות קול ב-1600 לכל כיוון, עם נתונים", "ברור, בלי קטיעות; הנתונים מגיעים", 0, "AB", LINK, 0),
    (VO, "לערבב: שולח 3200, מקבל שמוגדר ל-1600, ולהפך", "המקבל מזהה את הקצב", 0, "AB", LINK, 0),
    (HL, "‏IMBE HD LIVE בין שני המכשירים", "דיבור ברור לשני הכיוונים", 0, "AB", TXHD, 1),
    (HD, "‏HD DATA בין שני המכשירים", "טקסט, מיקום וקובץ מגיעים; המצב \"נמסר\" רק עם אישור", 0, "AB", TXHD, 1),
    (TX, "10 הודעות בעברית לכל כיוון", "הטקסט מדויק, כל הודעה פעם אחת", 1, "AB", LINK, 0),
    (TX, "הודעה עם בקשת אישור", "\"נמסר\" רק אחרי שהאישור הגיע", 1, "AB", LINK, 0),
    (TX, "הודעה לנמען כבוי, ואז להדליק אותו", "מספר ניסיונות מוגבל; אצל הנמען פעם אחת", 0, "AB", LINK, 0),
    (TX, "הודעה לנמען כבוי, ולעבור ערוץ תוך 5 שניות", "אין ניסיון חוזר בערוץ החדש", 1, "AB", LINK, 0),
    (GP, "שיתוף מיקום וסוללה אל המכשיר השני", "רק הוא מציג, עם גיל הנתון", 0, "AB", LINK, 0),
    (GP, "מעבר ערוץ, ואז הדלקה מחדש, בזמן שיתוף", "השיתוף נעצר ונשאר כבוי", 1, "AB", LINK, 0),
    (GW, "ה-Gateway שולח סטטוס (GWS1), מיקום וסוללה למכשיר", "מוצגים עם גיל; שידור אחד לכל דיווח, במסגרת המכסה", 1, "AB", "אישור בקובץ, בדף ובמכשיר", 0),
    (GW, "לכבות את ה-Gateway", "הערכים מתיישנים ל\"לא ידוע\", לא נשארים כאילו הם חדשים", 0, "AB", LINK, 0),
    (TG, "הודעה מהמכשיר אל צ'אט ניסיון אמיתי של הבעלים", "פעם אחת, הטקסט מדויק, רק לצ'אט המורשה", 1, "AB", "אישור Telegram נפרד", 0),
    (TG, "תשובה מ-Telegram אל המכשיר", "משודרת פעם אחת, רק אחרי הפעלת TX", 1, "AB", "אישור Telegram נפרד", 0),
    (US, "לנתק את הכבל בזמן ששידור מהמחשב פעיל", "השידור נפסק; TX מהמחשב כבוי אחרי החיבור", 1, "AB", LINK, 0),
    (RB, "לכבות באמצע הודעה עם אישור ולהדליק", "לא נשלח דבר לבד אחרי ההדלקה", 1, "AB", LINK, 0),
    (SD, "‏RSP1B מקליט ומפענח את שורות M17 וקול, בנפרד מהמכשירים", "אותם אות קריאה, טקסט וקול; אין שידור נוסף", 0, "AB", LINK, 0),
    (SD, "רוחב האות והתדר ב-RSP1B", "במרכז הערוץ, בלי פליטה חריגה", 0, "AB", LINK, 0),
]
STAGES = [("ללא שידור וללא קליטה", "1 אופליין", "O", OFF), ("קליטה בלבד", "2 קליטה בלבד", "R", RX), ("שידור, באישור נפרד", "3 שידור באישור", "T", TXS)]
FONT, INK, HEAD, EDIT, SOFT = "Arial", "1F2933", "1F4E5F", "FFF8DC", "EEF3F5"
thin = Side(style="thin", color="C5CED3")
BOX = Border(left=thin, right=thin, top=thin, bottom=thin)


def cell(ws, at, value=None, bold=False, fill=None, color=INK, size=11, box=False, center=False, fmt=None):
    c = ws[at]
    c.value = value
    c.font = Font(name=FONT, size=size, bold=bold, color=color)
    c.alignment = Alignment(horizontal="center" if center else "right", vertical="center", wrap_text=True, readingOrder=2)
    if fill:
        c.fill = PatternFill("solid", fgColor=fill)
    if box:
        c.border = BOX
    if fmt:
        c.number_format = fmt
    return c


def sheet(wb, title, widths, tab=HEAD, pages=1):
    ws = wb.create_sheet(title)
    ws.sheet_view.rightToLeft = True
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = tab
    for k, w in zip("ABCDEFGHIJKL", widths):
        ws.column_dimensions[k].width = w
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToHeight = "landscape", 9, pages
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws


def head(ws, row, names):
    for k, n in zip("ABCDEFGHIJKL", names):
        cell(ws, f"{k}{row}", n, True, HEAD, "FFFFFF", box=True, center=True)
    ws.row_dimensions[row].height = 32


def pick(ws, where, values):
    v = DataValidation(type="list", formula1='"' + ",".join(values) + '"', allow_blank=True, showErrorMessage=True, errorTitle="ערך לא מוכר", error="לבחור מהרשימה")
    ws.add_data_validation(v)
    v.add(where)


def paint(ws, where, first):
    for word, back, ink in ((PASS, "D5EBDD", "1B5E3A"), (FAIL, "F6D1CE", "8C1D18"), (BLOCKED, "E3E0EC", "4A3F6B")):
        ws.conditional_formatting.add(where, FormulaRule(formula=[f'{first}="{word}"'], fill=PatternFill("solid", bgColor=back), font=Font(color=ink, bold=True)))


def tests(wb, title, name, letter, rows):
    ws = sheet(wb, name, [8, 21, 46, 46, 9, 30, 12, 12, 14, 34], pages=0)
    cell(ws, "A1", f"FP3 RC1: שלב {name[0]}, {title}", True, size=15, color=HEAD)
    ws.merge_cells("A1:J1")
    note = {"O": "עומס דמה מחובר, איש לא נוגע ב-PTT. שורות \"מחשב\" לא דורשות מכשיר, והתוצאה שלהן נרשמת בעמודה A.",
            "R": "אף מכשיר לא משדר בשלב הזה. שורה חסומה נשארת חסומה עד שהתנאי שלה מתקיים; לא מחליפים אותה בשידור ממכשיר.",
            "T": "לא מתחילים לפני שבגיליון \"סיכום\" כתוב \"מותר להתחיל\". תדר והספק מותרים, אות הקריאה שלך, RSP1B לא מחובר ישירות למכשיר."}[letter]
    cell(ws, "A2", note)
    ws.merge_cells("A2:J2")
    ws.row_dimensions[1].height, ws.row_dimensions[2].height = 26, 32
    head(ws, 4, ["מזהה", "תחום", "מה עושים", "מה צריך לקרות", "עצירה?", "מה צריך לפני", "תוצאה A", "תוצאה B", "תאריך", "ראיה והערות"])
    for i, (area, do, want, stop, who, need, blocked) in enumerate(rows):
        r = 5 + i
        start = BLOCKED if blocked else OPEN
        a, b = (start, start) if who == "AB" else (start, NA)
        vals = [f"{letter}{i + 1:02d}", area, do, want, STOP if stop else None, ("מחשב" if who == "PC" and not need else need) or None, a, b, None, None]
        for k, v in zip("ABCDEFGHIJ", vals):
            cell(ws, f"{k}{r}", v, k == "A" or (k == "E" and stop), EDIT if k in "GHIJ" else None, "8C1D18" if k == "E" else INK, box=True, center=k in "AEGHI", fmt="dd/mm/yyyy" if k == "I" else None)
        ws.row_dimensions[r].height = 15.5 * max(1, *(-(-len(str(v or "")) // n) for v, n in ((area, 17), (do, 40), (want, 40), (need, 25)))) + 5
    last = 4 + len(rows)
    pick(ws, f"G5:H{last}", RESULTS)
    paint(ws, f"G5:H{last}", "G5")
    ws.freeze_panes = "C5"
    ws.auto_filter.ref = f"A4:J{last}"
    ws.print_title_rows = "4:4"
    return last


def book():
    wb = Workbook()
    wb.remove(wb.active)
    ws = sheet(wb, "הוראות", [30, 92], "8A6D3B")
    cell(ws, "A1", "M17Link FP3 RC1: חוברת קבלה לחומרה", True, size=17, color=HEAD)
    ws.merge_cells("A1:B1")
    ws.row_dimensions[1].height = 32
    lines = [
        ("מצב החוברת", "זו תוכנית. אף שורה בה עדיין לא בוצעה על מכשיר. עוד אין קושחת FP3 סופית."),
        ("מה ממלאים", "רק תאים בצבע הזה. את שאר התאים לא משנים: הסיכום מחושב מהם."),
        ("סדר העבודה", "קודם \"מכשירים ואישורים\", ואז שלבים 1, 2 ו-3. מכשיר B ראשון; A נשאר על FP2 עד ש-B עובר את שלב 1."),
        ("שלב 1: אופליין", "מחשב, או מכשיר אחד על עומס דמה. לא משדרים ולא תלויים באות."),
        ("שלב 2: קליטה בלבד", "המכשירים וה-RSP1B רק מקשיבים. אות בדיקה מגיע ממחולל בכבל בלבד, וגם הוא דורש אישור."),
        ("שלב 3: שידור באישור", "כל לחיצת PTT, כל אישור מסירה וכל תשובה של ה-Gateway הם שידור. צריך אישור נפרד לכל מכשיר."),
        (STOP, "כישלון בשורה כזו עוצר הכול. לא ממשיכים לשורה הבאה; פותחים את ROLLBACK_HE.md."),
        (PASS, "מה שכתוב ב\"מה צריך לקרות\" קרה במלואו, ויש ראיה: צילום, קובץ פלט או מספר."),
        (FAIL, "קרה משהו אחר. רושמים מה, גם אם בניסיון השני זה עבד."),
        (OPEN, "ברירת המחדל. מה שלא נבדק לא נרשם כ\"עבר\"."),
        (BLOCKED, "אי אפשר לבדוק כרגע, והסיבה בעמודה \"מה צריך לפני\"."),
        (NA, "הבדיקה לא שייכת למכשיר הזה."),
        ("עצירה מיידית", "שידור שלא יזמת, אתחול או קריסה, ערכי flash,‏ cal או rf אחרים, חום חריג, או מכשיר שנתקע במצב קליטה."),
        ("פרטיות", "לא מצרפים לחוברת גיבויים, codec, דף כיול או מספר סידורי. אין לשתף קושחה ממוזגת.")]
    for i, (k, v) in enumerate(lines, 3):
        cell(ws, f"A{i}", k, True, SOFT, box=True)
        cell(ws, f"B{i}", v, fill=EDIT if k == "מה ממלאים" else None, box=True)
        ws.row_dimensions[i].height = 36 if len(v) > 85 else 22
    r = len(lines) + 5
    cell(ws, f"A{r - 1}", "שורה לדוגמה (לא תוצאה אמיתית)", True, color=HEAD)
    ws.merge_cells(f"A{r - 1}:B{r - 1}")
    for i, (k, v) in enumerate([("מזהה", "O05"), ("מה עושים", "הדלקה ראשונה, עומס דמה מחובר"), ("תוצאה B", PASS), ("תאריך", "31/01/2027"),
                                ("ראיה והערות", "דוגמה: עלה תוך 6 שניות, צילום IMG_0042")]):
        cell(ws, f"A{r + i}", k, True, SOFT, box=True)
        cell(ws, f"B{r + i}", v, box=True)

    dv = sheet(wb, "מכשירים ואישורים", [44, 40, 40, 44], "8A6D3B")
    cell(dv, "A1", "מכשירים, קבצים ואישורים", True, size=15, color=HEAD)
    dv.merge_cells("A1:D1")
    dv.row_dimensions[1].height = 26
    head(dv, 3, ["פרט", "מכשיר A", "מכשיר B", "מאיפה לוקחים"])
    rows = [("תיקיית המכשיר", "C:\\dm32", "C:\\dm32-b", "לא מערבבים", 0), ("קושחת המקור", "DM32.NRF.01.049", None, "השורה האחרונה של identify", 1),
            ("כתובת דף הכיול", None, None, "השורה האחרונה של identify", 1), ("שבבי הזיכרון (progmem / q128)", None, None, "fp3\\device.json", 1),
            ("מספר COM", None, None, "מנהל ההתקנים", 1), ("סוג הערכה", None, None, "FP3.bat verify", 1), ("commit של הקושחה", None, None, "FP3.bat verify", 1),
            ("SHA-256 של היישום בלבד (64 תווים)", None, None, "BUILD_MANIFEST.json", 1), ("SHA-256 של הקובץ הממוזג (64 תווים)", None, None, "FP3.bat connected", 1),
            ("העתק של הגיבוי במקום נוסף?", None, None, "כן / לא", 1), ("אישור התקנה: שם ותאריך", None, None, "הבעלים בלבד", 1),
            ("אישור שידור: שם, תאריך, תדר והספק", None, None, "הבעלים בלבד, אחרי שלבים 1 ו-2", 1), ("אישור מחולל אותות", None, None, "הבעלים בלבד, אם יש מחולל", 1),
            ("אישור Telegram אמיתי: צ'אט ניסיון", None, None, "הבעלים בלבד. לא רושמים כאן token", 1), ("מי בדק", None, None, "", 1)]
    for i, (k, a, b, src, edit) in enumerate(rows, 4):
        cell(dv, f"A{i}", k, True, SOFT, box=True)
        for col, v in (("B", a), ("C", b)):
            cell(dv, f"{col}{i}", v, fill=EDIT if edit else None, box=True, fmt="@")
        cell(dv, f"D{i}", src, box=True)
        dv.row_dimensions[i].height = 24
    at = {k: i for i, (k, *_x) in enumerate(rows, 4)}
    kind, app, merged = at["סוג הערכה"], at["SHA-256 של היישום בלבד (64 תווים)"], at["SHA-256 של הקובץ הממוזג (64 תווים)"]
    copy, inst, trans = at["העתק של הגיבוי במקום נוסף?"], at["אישור התקנה: שם ותאריך"], at["אישור שידור: שם, תאריך, תדר והספק"]
    pick(dv, f"B{kind}:C{kind}", ["FIXTURE", "UNVERIFIED", "APPROVED"])
    pick(dv, f"B{copy}:C{copy}", ["כן", "לא"])

    lasts = [tests(wb, t, n, k, rows_) for t, n, k, rows_ in STAGES]

    sm = sheet(wb, "סיכום", [34, 15, 15, 15, 15, 15, 15, 15, 15], "2E7D5B")
    D = "'מכשירים ואישורים'!"
    cell(sm, "A1", "סיכום", True, size=15, color=HEAD)
    cell(sm, "A2", "הכול כאן מחושב. לא מקלידים בגיליון הזה.")
    sm.merge_cells("A2:I2")
    head(sm, 4, ["", "מכשיר A", "מכשיר B"])

    def rng(s, col):
        return f"'{STAGES[s][1]}'!${col}$5:${col}${lasts[s]}"

    def left(s, col):       # stop rows that have not passed (a blocked one stops as well), not counting what does not belong to this radio
        return f'COUNTIFS({rng(s, "E")},"{STOP}",{rng(s, col)},"<>{PASS}",{rng(s, col)},"<>{NA}")'
    for d, col in (("B", "G"), ("C", "H")):
        sha_ok = f'AND(LEN({D}{d}{app})=64,LEN({D}{d}{merged})=64,{D}{d}{app}<>{D}{d}{merged})'
        ready = f'AND({D}{d}{kind}="APPROVED",{sha_ok},{D}{d}{copy}="כן",{D}{d}{inst}<>"")'
        bad = "+".join(f'COUNTIFS({rng(s, "E")},"{STOP}",{rng(s, col)},"{FAIL}")' for s in range(3))
        todo = "+".join(f'COUNTIF({rng(s, col)},"{w}")' for s in range(3) for w in (OPEN, BLOCKED, FAIL)) + "+" + "+".join(f"COUNTBLANK({rng(s, col)})" for s in range(3))
        block = f'COUNTIFS({rng(1, "E")},"{STOP}",{rng(1, col)},"{BLOCKED}")'
        for r, label, f in ((5, "הערכה מאושרת וההתקנה אושרה?", f'=IF({ready},"כן","לא")'),
                            (6, "שורות עצירה שנכשלו", f"={bad}"),
                            (7, "שורות עצירה פתוחות: שלב 1", f"={left(0, col)}"),
                            (8, "שורות עצירה פתוחות: שלב 2, בלי חסומות", f"={left(1, col)}-{block}"),
                            (9, "שורות שלא עברו עדיין, כל השלבים", f"={todo}"),
                            (10, "שלב 3, שידור", f'=IF({d}6>0,"אסור: שורת עצירה נכשלה",IF(OR({d}5<>"כן",{d}7>0,{d}8>0),"אסור: שלבים 1 ו-2 לא הושלמו",IF({D}{d}{trans}="","אסור: אין אישור שידור","מותר להתחיל")))'),
                            (11, "מסקנה", f'=IF({d}6>0,"נעצר: ROLLBACK_HE.md",IF({d}5<>"כן","לא מוכן: אין קושחה מאושרת",IF({d}9>0,"לא הושלם","עבר את כל הבדיקות")))')):
            cell(sm, f"A{r}", label, True, SOFT, box=True)
            cell(sm, f"{d}{r}", f, r > 9, box=True, center=True, fmt="0" if r in (6, 7, 8, 9) else None)
    for r in range(5, 12):
        sm.row_dimensions[r].height = 48 if r > 9 else 24
    for word, back in (("אסור", "F6D1CE"), ("נעצר", "F6D1CE"), ("לא ", "FBE8C8"), ("מותר", "D5EBDD"), ("עבר", "D5EBDD")):
        sm.conditional_formatting.add("B10:C11", FormulaRule(formula=[f'LEFT(B10,{len(word)})="{word}"'], fill=PatternFill("solid", bgColor=back)))
    cell(sm, "A13", "לפי תחום, שני המכשירים יחד", True, size=13, color=HEAD)
    head(sm, 14, ["תחום", "שלב 1", "שלב 2", "שלב 3", PASS, FAIL, OPEN, BLOCKED, "אחוז שעבר"])
    for i, area in enumerate(AREAS, 15):
        cell(sm, f"A{i}", area, True, SOFT, box=True)
        for s, k in enumerate("BCD"):
            cell(sm, f"{k}{i}", f'=COUNTIF({rng(s, "B")},$A{i})', box=True, center=True, fmt="0")
        for k, w in zip("EFGH", (PASS, FAIL, OPEN, BLOCKED)):
            cell(sm, f"{k}{i}", "=" + "+".join(f'COUNTIFS({rng(s, "B")},$A{i},{rng(s, c)},"{w}")' for s in range(3) for c in "GH"), box=True, center=True, fmt="0")
        cell(sm, f"I{i}", f"=IF(SUM(E{i}:H{i})=0,0,E{i}/SUM(E{i}:H{i}))", box=True, center=True, fmt="0%")
    e = 14 + len(AREAS)
    cell(sm, f"A{e + 1}", "סך הכול", True, SOFT, box=True)
    for k in "BCDEFGH":
        cell(sm, f"{k}{e + 1}", f"=SUM({k}15:{k}{e})", True, SOFT, box=True, center=True, fmt="0")
    cell(sm, f"I{e + 1}", f"=IF(SUM(E{e + 1}:H{e + 1})=0,0,E{e + 1}/SUM(E{e + 1}:H{e + 1}))", True, SOFT, box=True, center=True, fmt="0%")
    cell(sm, f"A{e + 3}", "שלבים 1 עד 3: מספר השורות. העמודות \"עבר\" עד \"חסום\": תוצאות, אחת לכל מכשיר. \"לא רלוונטי\" לא נספר.")
    sm.merge_cells(f"A{e + 3}:I{e + 3}")
    wb.properties.creator, wb.properties.title = "M17Link", "FP3 RC1 hardware acceptance (plan)"
    return wb


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    book().save(out)
    print(f"{out}: {sum(len(s[3]) for s in STAGES)} tests")
