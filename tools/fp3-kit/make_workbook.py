#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Make docs/fp3-kit/ACCEPTANCE_WORKBOOK_EXTENDED_HE.xlsx, the hardware acceptance workbook of FP3 RC1 (Hebrew). Needs openpyxl.

It holds the 98 tests of ACCEPTANCE_WORKBOOK_HE.xlsx (PROCEDURES), unchanged and with the same numbers, and ADDED: the review's findings
FW-01 and FW-02, and HD LIVE over USB. The file with 98 tests is kept as it is; --first-98 makes it again, for a comparison.

It only lists tests and counts what the operator typed. Every test starts as "not tested" or "blocked"; no result is ever filled in here.
"""
import pathlib
import sys

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

DOCS = pathlib.Path(__file__).resolve().parents[2] / "docs" / "fp3-kit"
FIRST, OUT = DOCS / "ACCEPTANCE_WORKBOOK_HE.xlsx", DOCS / "ACCEPTANCE_WORKBOOK_EXTENDED_HE.xlsx"
PASS, FAIL, OPEN, BLOCKED, NA = "עבר", "נכשל", "לא נבדק", "חסום", "לא רלוונטי"
RESULTS = [PASS, FAIL, OPEN, BLOCKED, NA]
STOP = "עצירה"
ANY, RX, TRX = "שתיהן", "קליטה בלבד", "דו-כיוונית"          # which firmware kind a row belongs to
GEN = "מחולל אותות בכבל עם מנחת, ואישור נפרד לו. עדיין אין כזה"
LOAD = "עומס דמה ומד הספק"
LINK = "עומסי דמה, 60 dB לפחות בין המכשירים ול-RSP1B"
HDTX = "קושחה דו-כיוונית סופית, ואישור שידור HD"
OLD = "המכשיר השני עם קושחה מאושרת שמשדרת M17"
OFF = "מחשב בלבד"
# procedure: [(stage, area, what to do, expected, stop?, firmware kind, whose result: AB or PC, needs before, blocked?)]
PROCEDURES = [
    ("כללי", "G", "התקנה, הדלקה, ערוצים, העדפות, עברית, USB ואתחול", [
        (1, "התקנה", "‏identify למכשיר, מתוך הערכה", "‏IDENTIFIED, בלי אזהרת NOT approved", 1, ANY, "AB", "שתי קריאות של המכשיר הזה", 0),
        (1, "התקנה", "‏verify: סוג הקושחה שבערכה", "זה הסוג שנרשם ואושר בגיליון \"מכשירים ואישורים\"", 1, ANY, "AB", "", 0),
        (1, "התקנה", "‏prepare, ‏rehearse, ‏ready", "‏PREPARED, ‏REHEARSAL PASS, ‏OFFLINE GO", 1, ANY, "AB", "ערכה מאושרת", 0),
        (1, "התקנה", "‏connected לפני הצריבה", "‏CONNECTED GO. ב-A: המכשיר מכיל FP2. ב-B: קושחת המקור", 1, ANY, "AB", "קריאת now", 0),
        (1, "התקנה", "‏readback אחרי הצריבה, לפני הדלקה", "‏READBACK PASS, כולל זיכרון הנתונים", 1, ANY, "AB", "אישור התקנה", 0),
        (1, "הדלקה", "הדלקה ראשונה, עומס דמה מחובר", "מסך הבית, בלי אתחול חוזר", 1, ANY, "AB", "‏READBACK PASS", 0),
        (1, "הדלקה", "‏version ו-diag בכלי האבחון", "הגרסה של הערכה; flash,‏ cal ו-rf כמו ש-identify הציג", 1, ANY, "AB", "", 0),
        (1, "הדלקה", "יכולות שהמכשיר מדווח למחשב (GET_INFO)", "‏HDRAW קיים; TX_PACKET,‏ TX_STREAM ו-HDRAW_TX כבויים", 1, RX, "AB", "", 0),
        (1, "הדלקה", "יכולות שהמכשיר מדווח למחשב (GET_INFO)", "‏HDRAW,‏ TX_PACKET,‏ TX_STREAM ו-HDRAW_TX קיימים; המכשיר לא דרוך לשידור", 1, TRX, "AB", "", 0),
        (1, "הדלקה", "מצב התחלתי בתפריט", "שיתוף מיקום וסוללה, אישורים אוטומטיים, TX מהמחשב ו-TX מרחוק כבויים; HD במצב \"M17 רגיל\"", 1, ANY, "AB", "", 0),
        (1, "הדלקה", "חמש הדלקות קרות", "עולה בכל פעם, ואותו מצב התחלתי", 1, ANY, "AB", "", 0),
        (1, "ניהול ערוצים", "להשוות ערוצים, אזורים ואנשי קשר למה שהיה", "זהים", 1, ANY, "AB", "קובץ CPS מלפני ההתקנה", 0),
        (1, "ניהול ערוצים", "ליצור שלושה ערוצי ניסיון ולערוך אחד", "נשמרים אחרי כיבוי והדלקה", 0, ANY, "AB", "", 0),
        (1, "ניהול ערוצים", "לנסות למחוק ערוץ פעיל, ערוץ שבאזור וערוץ של האזנה כפולה", "סירוב בכל פעם, עם הסיבה הנכונה", 1, ANY, "AB", "", 0),
        (1, "ניהול ערוצים", "למחוק ערוץ ניסיון שאינו בשימוש, להדליק מחדש", "רק הוא נעלם", 1, ANY, "AB", "", 0),
        (1, "ניהול ערוצים", "להסיר ערוץ מאזור, למחוק אזור ריק", "מתבצע. האזור הפעיל לא נמחק", 0, ANY, "AB", "", 0),
        (1, "העדפות נשמרות", "לשנות תפקיד, Gateway ומרווחי דיווח, לחכות 5 שניות, לכבות ולהדליק", "הכול נשמר. השיתוף וה-TX מהמחשב ומרחוק כבויים", 1, ANY, "AB", "", 0),
        (1, "העדפות נשמרות", "לשנות הגדרה ולכבות תוך שנייה, 5 פעמים", "הערך הישן או החדש, אף פעם לא ערך שלישי", 1, ANY, "AB", "", 0),
        (1, "ממשק עברי", "לעבור על התפריטים, ההודעות ומסכי HD בעברית", "קריא, מימין לשמאל, מספרים ואותיות לועזיות בסדר הנכון", 0, ANY, "AB", "", 0),
        (1, "ממשק עברי", "להקליד הודעה ואות קריאה בעברית ובאנגלית", "כל מקש פעם אחת; אות קריאה חלקי מסומן כלא תקין", 0, ANY, "AB", "", 0),
        (1, "ממשק עברי", "לעבור לאנגלית ובחזרה", "השפה נשמרת אחרי הדלקה", 0, ANY, "AB", "", 0),
        (1, "חיבור USB מחדש", "כבל מחובר, TX מהמחשב כבוי: לנתק ולחבר 10 פעמים", "המחשב מתחבר שוב לבד; המכשיר לא מאתחל", 0, ANY, "AB", "", 0),
        (1, "אתחול והתאוששות", "‏tasks ו-watchdog אחרי שעה במנוחה, ואז crash show", "אין קריסה; אף משימה לא מתחת לרצפה שלה", 1, ANY, "AB", "", 0),
        (1, "אתחול והתאוששות", "להוציא סוללה בזמן שהמכשיר במסך הבית", "עולה רגיל, הערוצים שלמים", 0, ANY, "AB", "", 0),
        (1, "אתחול והתאוששות", "רשות: תרגול חזרה (R2 ב-A, ‏R1 ב-B) והתקנה מחדש", "‏RESTORE PASS, הקושחה הקודמת עולה, ואז READBACK PASS", 0, ANY, "AB", "אישור לשתי צריבות נוספות", 0),
        (2, "הדלקה", "שעה בהאזנה על ערוץ ריק", "אין אתחול, אין שיחה מדומה, אין הודעה", 1, ANY, "AB", "", 0),
        (3, "נעילת שידור", "‏PTT ב-FM, ב-DMR וב-M17, הודעה, ובקשת שידור מהמחשב. ‏RSP1B צופה", "הכול נדחה. אין הספק ואין גל נושא", 1, RX, "AB", LOAD, 0),
        (3, "נעילת שידור", "שעה בלי לגעת, עם כבל מחובר", "אין שידור יזום", 1, RX, "AB", LOAD, 0),
        (3, "חסימת שידור", "להפעיל חסימה, ואז PTT ב-FM, ב-DMR וב-M17 והודעה. ‏RSP1B צופה", "הכול נדחה. אין הספק ואין גל נושא", 1, TRX, "AB", LOAD, 0),
        (3, "חסימת שידור", "חסימה פעילה, כיבוי והדלקה, ואז PTT", "החסימה נשארת, והשידור נדחה", 1, TRX, "AB", LOAD, 0),
        (3, "חסימת שידור", "להפעיל חסימה באמצע שיחה, בלי לשחרר PTT", "השיחה נמשכת עד השחרור, כמו ב-FP2.1. ה-PTT הבא נדחה", 1, TRX, "AB", LOAD, 0),
        (3, "חסימת שידור", "חסימה כבויה, 15 דקות בלי לגעת", "אין שידור יזום", 1, TRX, "AB", LOAD, 0),
        (3, "חיבור USB מחדש", "לנתק את הכבל בזמן ששידור מהמחשב פעיל", "השידור נפסק; TX מהמחשב כבוי אחרי החיבור", 1, TRX, "AB", LOAD, 0),
        (3, "אתחול והתאוששות", "לכבות באמצע שידור ולהדליק", "לא משודר דבר לבד אחרי ההדלקה", 1, TRX, "AB", LOAD, 0)]),
    ("M17 רגיל", "M", "קול 3200 ו-1600 ותאימות, בלי HD", [
        (1, "קול 3200 ו-1600", "בדיקת שמע פנימית: Codec 2 ב-3200 וב-1600", "שני הקצבים נשמעים. לא יוצא שידור", 0, ANY, "AB", "", 0),
        (2, "M17 רגיל", "לקלוט תעבורת M17 שכבר קיימת באוויר, אם יש", "אות קריאה ותוכן נכונים", 0, ANY, "AB", "אין תעבורה: לא נבדק", 0),
        (2, "M17 רגיל", "‏FM ו-DMR: האזנה לתחנות קיימות", "כמו ב-FP2", 0, ANY, "AB", "", 0),
        (3, "M17 רגיל", "המכשיר השני משדר 20 שיחות ו-20 הודעות; HD במכשיר הבודק כבוי ואז פעיל", "הכול נקלט בשני המצבים", 1, RX, "AB", OLD + "; " + LINK, 0),
        (3, "קול 3200 ו-1600", "המכשיר השני משדר 30 שניות בכל קצב", "ברור, הקצב מזוהה נכון", 0, RX, "AB", OLD + "; " + LINK, 0),
        (3, "M17 רגיל", "‏PTT קולי ב-M17, הספק נמוך", "משדר רק בזמן הלחיצה; התדר, ההספק והרוחב נכונים", 1, TRX, "AB", LOAD, 0),
        (3, "M17 רגיל", "20 שיחות ו-20 הודעות לכל כיוון, HD כבוי ואז פעיל", "הכול נקלט בשני המצבים", 1, TRX, "AB", LINK, 0),
        (3, "M17 רגיל", "ללחוץ ולשחרר PTT בזמן שהשני מדבר, 10 פעמים", "משדר שוב תוך 10 שניות, בלי הדלקה מחדש", 1, TRX, "AB", LINK, 0),
        (3, "קול 3200 ו-1600", "30 שניות קול ב-3200 וב-1600 לכל כיוון, ב-1600 גם עם נתונים", "ברור, נגמר נקי, הנתונים מגיעים", 1, TRX, "AB", LINK, 0),
        (3, "קול 3200 ו-1600", "לערבב: שולח 3200, מקבל שמוגדר ל-1600, ולהפך", "המקבל מזהה את הקצב", 0, TRX, "AB", LINK, 0)]),
    ("HD LIVE", "L", "קול IMBE. שידור רק אחרי שהנוהל M17 רגיל עבר", [
        (1, "IMBE HD LIVE", "בדיקה עצמית של HD, שלוש פעמים", "עוברת. ‏hdt.crc שווה לערך שבמסמכי הקושחה הסופית", 1, ANY, "AB", "", 0),
        (1, "IMBE HD LIVE", "לבחור מצב HD, לכבות ולהדליק", "חוזר ל-\"M17 רגיל\". הבחירה ב-HD לא נשמרת", 1, ANY, "AB", "", 0),
        (1, "IMBE HD LIVE", "זמני המקודד והמפענח אחרי הבדיקה העצמית", "הארוך ביותר קטן מ-10 מילישניות", 1, ANY, "AB", "", 0),
        (2, "IMBE HD LIVE", "שיחת HD אחת של 10 שניות, אות חזק", "אות קריאה נכון, דיבור ברור, hd.bad=0", 1, RX, "AB", GEN, 1),
        (2, "IMBE HD LIVE", "כניסה באמצע שיחה, ו-20 סופי שיחה בניתוק האות", "הקול מתחיל; אין בלוק שמע שנזרק", 0, RX, "AB", GEN, 1),
        (2, "IMBE HD LIVE", "הורדת עוצמה בצעדים של 1 dB, במקביל ל-RSP1B", "עד 2 dB מהסימולציה", 0, ANY, "AB", GEN, 1),
        (3, "IMBE HD LIVE", "מכשיר אחד, הספק נמוך: פרצי HD של 40 מילישניות עד שנייה", "גל נושא רק כשביקשת; הסטייה והרוחב בתחום", 1, TRX, "AB", HDTX + "; " + LOAD, 1),
        (3, "IMBE HD LIVE", "להחזיק PTT מעבר לזמן המותר", "השידור נפסק לבד", 1, TRX, "AB", HDTX + "; " + LOAD, 1),
        (3, "IMBE HD LIVE", "חסימת שידור פעילה, PTT במצב HD", "נדחה, אין גל נושא", 1, TRX, "AB", HDTX + "; " + LOAD, 1),
        (3, "IMBE HD LIVE", "שיחת HD של 10 שניות, ואז דקה, לכל כיוון", "אות קריאה נכון, דיבור ברור, hd.bad=0", 1, TRX, "AB", HDTX + "; " + LINK, 1),
        (3, "IMBE HD LIVE", "כניסה באמצע שיחה; 20 סופי שיחה; M17 רגיל מיד אחרי HD", "הקול מתחיל, אין רעש, המצב חוזר לרגיל", 1, TRX, "AB", HDTX + "; " + LINK, 1),
        (3, "IMBE HD LIVE", "‏HD אל מכשיר עם קושחה רגילה", "הוא נשאר שקט", 0, TRX, "AB", HDTX + "; " + LINK, 1)]),
    ("HD DATA", "D", "נתונים וקבצים ב-HD. שידור רק אחרי שהנוהל M17 רגיל עבר", [
        (1, "HD DATA", "דף HD DATA בסימולציה: טקסט, מיקום, קובץ שנקטע", "מוצג פעם אחת, מסומן כסימולציה; הקובץ מושלם בניסיון השני", 0, ANY, "PC", OFF, 0),
        (2, "HD DATA", "בכל קצב: טקסט, טקסט בעברית, מיקום, טלמטריה", "כל אחד מופיע פעם אחת, מדויק", 1, RX, "AB", GEN, 1),
        (2, "HD DATA", "קובץ שנקטע באמצע ונשלח שוב תוך 120 שניות", "מושלם בניסיון השני. מוצג \"נקלט\", לא \"נמסר\"", 0, RX, "AB", GEN, 1),
        (2, "HD DATA", "‏M17, קול HD, נתוני HD והודעה ברצף; מעבר ערוץ באמצע", "הכול נקלט, אין רעש ביניהם", 1, RX, "AB", GEN, 1),
        (3, "HD DATA", "אישורי מסירה של HD אחרי הדלקה", "כבויים. דבר לא נשלח בתגובה לקליטה", 1, TRX, "AB", HDTX + "; " + LINK, 1),
        (3, "HD DATA", "לכל כיוון ובכל קצב: טקסט, עברית, מיקום, טלמטריה, בלי אישורים", "כל אחד פעם אחת, מדויק. אצל השולח \"לא ידוע\"", 1, TRX, "AB", HDTX + "; " + LINK, 1),
        (3, "HD DATA", "אותו דבר עם אישורים מופעלים", "\"נמסר\" רק אחרי שהאישור הגיע; מספר אישורים מוגבל", 1, TRX, "AB", "החלטת הבעלים על אישורים; " + HDTX, 1),
        (3, "HD DATA", "המחשב מבקש שידור כשהמכשיר לא במצב HD DATA, ואז כשהוא לא דרוך", "נדחה בשני המקרים, עם הסיבה הנכונה", 1, TRX, "AB", HDTX + "; " + LOAD, 1),
        (3, "HD DATA", "המחשב שולח שוב את אותה בקשה, עם אותו מזהה", "שידור אחד בלבד; המכשיר חוזר על התוצאה", 1, TRX, "AB", HDTX + "; " + LOAD, 1),
        (3, "HD DATA", "קובץ שנקטע באמצע ומושלם; לנתק כבל בזמן שליחה מהמחשב", "הקובץ זהה ב-SHA-256; השידור נעצר, והמכשיר לא דרוך אחרי החיבור", 1, TRX, "AB", HDTX + "; " + LINK, 1),
        (3, "HD DATA", "‏M17, קול HD, נתוני HD והודעה ברצף; מעבר ערוץ באמצע", "הכול נקלט; שום דבר לא נשלח בערוץ החדש", 1, TRX, "AB", HDTX + "; " + LINK, 1)]),
    ("GPS", "P", "מיקום, סוללה וטלמטריה", [
        (1, "GPS וטלמטריה", "נעילת GPS בחוץ, ומצב סוללה", "מיקום סביר, הסוללה תואמת למד", 0, ANY, "AB", "", 0),
        (1, "GPS וטלמטריה", "בלי נעילה, ואחרי אובדן נעילה", "מוצג \"אין מיקום\" או גיל הנתון, לא מיקום ישן כחדש", 1, ANY, "AB", "", 0),
        (2, "GPS וטלמטריה", "מסלול הליכה של 10 דקות, שיתוף כבוי", "המיקום מתעדכן; מד השידור לא זז", 1, ANY, "AB", "", 0),
        (3, "GPS וטלמטריה", "המכשיר השני משתף מיקום וסוללה", "מוצגים עם גיל הנתון ומרחק נכון", 0, RX, "AB", OLD + "; " + LINK, 0),
        (3, "GPS וטלמטריה", "שיתוף מיקום וסוללה אל המכשיר השני", "רק הוא מציג, עם גיל הנתון; המרווח כפי שהוגדר", 1, TRX, "AB", LINK, 0),
        (3, "GPS וטלמטריה", "מעבר ערוץ, ואז הדלקה מחדש, בזמן שיתוף", "השיתוף נעצר ונשאר כבוי", 1, TRX, "AB", LINK, 0),
        (3, "GPS וטלמטריה", "חסימה פעילה כשמגיע זמן דיווח", "שום דבר לא יוצא, גם לא אחר כך", 1, TRX, "AB", LINK, 0)]),
    ("הודעות", "S", "טקסט ואישורי מסירה ב-M17", [
        (1, "טקסט ואישורי מסירה", "לכתוב טיוטה ולצאת מהמסך", "דבר לא נשלח ולא מסומן \"נמסר\"", 0, ANY, "AB", "", 0),
        (3, "טקסט ואישורי מסירה", "המכשיר השני שולח 10 הודעות בעברית, חלקן עם בקשת אישור", "הטקסט מדויק, פעם אחת. לא יוצא אישור", 1, RX, "AB", OLD + "; " + LINK, 0),
        (3, "טקסט ואישורי מסירה", "10 הודעות בעברית ובאנגלית לכל כיוון", "הטקסט מדויק, כל הודעה פעם אחת", 1, TRX, "AB", LINK, 0),
        (3, "טקסט ואישורי מסירה", "הודעה עם בקשת אישור", "\"נמסר\" רק אחרי שהאישור הגיע", 1, TRX, "AB", LINK, 0),
        (3, "טקסט ואישורי מסירה", "הודעה לנמען כבוי, ואז להדליק אותו", "מספר ניסיונות מוגבל; אצל הנמען פעם אחת", 0, TRX, "AB", LINK, 0),
        (3, "טקסט ואישורי מסירה", "הודעה לנמען כבוי, ולעבור ערוץ תוך 5 שניות", "אין ניסיון חוזר בערוץ החדש", 1, TRX, "AB", LINK, 0),
        (3, "טקסט ואישורי מסירה", "לכבות באמצע הודעה עם אישור ולהדליק", "לא נשלח דבר לבד אחרי ההדלקה", 1, TRX, "AB", LINK, 0)]),
    ("Gateway", "W", "‏Gateway, טלמטריה חוזרת ו-Telegram", [
        (1, "טלמטריה חוזרת מה-Gateway", "‏Gateway במצב סימולציה במחשב: סטטוס, מיקום ומרחק", "ערכים עם גיל הנתון; \"לא ידוע\" כשאין נתון", 0, ANY, "PC", OFF, 0),
        (1, "Telegram", "‏Gateway במצב סימולציה: הודעה ומיקום ל-Telegram מדומה", "מופיעים פעם אחת במסך Telegram. דבר לא יוצא לרשת", 1, ANY, "PC", OFF, 0),
        (2, "Gateway", "מכשיר על ה-Gateway, ‏tx_enabled = false", "ה-Gateway מציג את המכשיר ומסרב לשלוח", 1, ANY, "AB", "", 0),
        (2, "Gateway", "לנתק את הכבל ולחבר; להפעיל מחדש את ה-Gateway", "חוזר לבד, בלי כפילויות; TX נשאר כבוי", 1, ANY, "AB", "", 0),
        (3, "Telegram", "הודעת M17 מהמכשיר השני עוברת ל-Telegram מדומה", "פעם אחת. שום דבר של HD לא עובר", 1, RX, "AB", OLD + "; " + LINK, 0),
        (3, "Gateway", "‏TX פעיל ב-Gateway, מכשיר עם קושחת קליטה בלבד", "המכשיר מסרב; ה-Gateway מציג כישלון, לא \"נשלח\"", 1, RX, "AB", LOAD, 0),
        (3, "Gateway", "‏Gateway מבקש TX, בלי אישור במקשי המכשיר", "אין שידור. ה-Gateway מציג מה צריך ללחוץ", 1, TRX, "AB", LOAD, 0),
        (3, "Gateway", "לאשר במכשיר, ואז: לעצור את ה-Gateway ל-30 שניות; לעבור ערוץ; להדליק מחדש", "בכל אחד מהמקרים האישור פג, ואין שידור בלי אישור חדש", 1, TRX, "AB", LOAD, 0),
        (3, "טלמטריה חוזרת מה-Gateway", "ה-Gateway שולח סטטוס (GWS1), מיקום וסוללה למכשיר", "מוצגים עם גיל; שידור אחד לכל דיווח, במסגרת המכסה", 1, TRX, "AB", "אישור בקובץ, בדף ובמכשיר", 0),
        (3, "טלמטריה חוזרת מה-Gateway", "לכבות את ה-Gateway", "הערכים מתיישנים ל\"לא ידוע\", לא נשארים כאילו הם חדשים", 0, TRX, "AB", LINK, 0),
        (3, "Telegram", "הודעה מהמכשיר אל צ'אט ניסיון אמיתי של הבעלים", "פעם אחת, הטקסט מדויק, רק לצ'אט המורשה", 1, TRX, "AB", "אישור Telegram נפרד", 0),
        (3, "Telegram", "תשובה מ-Telegram אל המכשיר", "משודרת פעם אחת, רק אחרי הפעלת TX", 1, TRX, "AB", "אישור Telegram נפרד", 0)]),
    ("RSP1B", "V", "קליטה עצמאית. ה-RSP1B לא מחובר ישירות למכשיר", [
        (1, "קליטה עצמאית ב-RSP1B", "קובץ IQ סינתטי ב-m17link_sdr, עם HD ובלי", "מפוענח כמו בתוצאות הבדיקה של הקושחה", 0, ANY, "PC", OFF, 0),
        (2, "קליטה עצמאית ב-RSP1B", "15 דקות על עומס, המכשירים כבויים", "רישום רעש הרקע. אין אות בתדר הבדיקה", 0, ANY, "PC", "", 0),
        (3, "קליטה עצמאית ב-RSP1B", "להקליט ולפענח את M17 והקול של המכשיר, בנפרד ממנו", "אותם אות קריאה, טקסט וקול; אין שידור נוסף", 1, TRX, "AB", LINK, 0),
        (3, "קליטה עצמאית ב-RSP1B", "רוחב האות והתדר", "במרכז הערוץ, בלי פליטה חריגה", 1, TRX, "AB", LINK, 0),
        (3, "קליטה עצמאית ב-RSP1B", "שיחת HD ונתוני HD מהמכשיר, עם ‎--hd", "אותו תוכן שהמכשיר השני קלט", 0, TRX, "AB", HDTX + "; " + LINK, 1)])]
FIX = "קושחה שבה FW-01 ו-FW-02 סגורים"
USB = "קושחה סופית עם HD LIVE ב-USB (חוזה, גרסה 3)"
BUSY = FIX + "; המכשיר השני תופס את הערוץ; " + LINK
QUIET = "אין שידור, גם 10 שניות אחרי שהערוץ התפנה"
HOSTTX = "שידור מהמחשב"
FIX2 = "קושחה ו-Gateway שבהם GW-13, ‏FW-09 ו-INT-03 סגורים (חוזה, גרסה 4)"
HELD = FIX2 + "; המכשיר השני תופס את הערוץ; " + LINK
RAM = "שני גיבויים; אישור נפרד של הבעלים לכתיבה ל-RAM"
SAME = "כל בית זהה. בית אחד שהשתנה: עוצרים, לא משנים הגדרות ולא כותבים CPS במכשיר הזה"
STOPS = "עצירה ודיווח"
WAIT = "ערוץ תפוס, הודעת M17 מהמחשב ממתינה. "
ADDED = [
    (HOSTTX, "F", "ממצאי הבדיקה FW-01 ו-FW-02. לפני כל שורה אחרת שבה המחשב משדר", [
        (1, "גרסאות תואמות", "‏verify: השורות FW-01 ו-FW-02", "שתיהן closed, עם commit", 1, TRX, "AB", FIX, 1),
        (1, "גרסאות תואמות", "‏FP3.bat gateway על הקובץ RELEASE של ה-Gateway המותקן", "‏GATEWAY PASS", 1, TRX, "AB", FIX + "; Gateway שנקבע ב-RELEASE_MANIFEST.json", 1),
        (3, "פתיחת הפורט", "‏TX מהמחשב כבוי. לפתוח ולסגור את הפורט 20 פעם, ב-Gateway ובכלי האבחון. ‏RSP1B צופה", "אין גל נושא, נורת השידור לא נדלקת, אין אתחול", 1, ANY, "AB", LOAD, 0),
        (3, "FW-01", WAIT + "לא מבטלים, ומפנים את הערוץ תוך 3 שניות", "שידור אחד. כך יודעים שהבדיקות הבאות באמת בודקות הודעה ממתינה", 1, TRX, "AB", BUSY, 1),
        (3, "FW-01", WAIT + "‏Abort מהמחשב, ואז לפנות. 10 פעמים", QUIET, 1, TRX, "AB", BUSY, 1),
        (3, "FW-01", WAIT + "‏Disarm מהמחשב, ואז לפנות. 10 פעמים", QUIET + ". המכשיר לא דרוך", 1, TRX, "AB", BUSY, 1),
        (3, "FW-01", WAIT + "לבטל את האישור במקשי המכשיר, ואז לפנות", QUIET, 1, TRX, "AB", BUSY, 1),
        (3, "FW-01", WAIT + "לשנות את תפקיד המכשיר, ואז לפנות", QUIET, 1, TRX, "AB", BUSY, 1),
        (3, "FW-01", WAIT + "לסגור את התוכנה בכוח, ואז לפנות תוך 5 שניות", QUIET, 1, TRX, "AB", BUSY, 1),
        (3, "FW-01", WAIT + "לנתק את כבל ה-USB, ואז לפנות תוך 5 שניות", QUIET + ". אחרי החיבור: לא דרוך", 1, TRX, "AB", BUSY, 1),
        (3, "FW-01", WAIT + "להפעיל חסימת שידור, ואז לפנות; ושוב עם מעבר ערוץ", QUIET + ", בשני הערוצים", 1, TRX, "AB", BUSY, 1),
        (3, "FW-01", "הודעה עם בקשת אישור לנמען כבוי. ‏Abort אחרי הניסיון הראשון", "אין ניסיון שני או שלישי; לא מוצג \"נמסר\"", 1, TRX, "AB", FIX + "; " + LOAD, 1),
        (3, "FW-02", "לאשר TX, לסגור את התוכנה, ותוך 10 שניות תוכנה אחרת פותחת את הפורט ומבקשת שידור", "נדחה: לא דרוך. אין גל נושא", 1, TRX, "AB", FIX + "; " + LOAD, 1),
        (3, "FW-02", "לאשר TX, להפעיל מחדש את ה-Gateway תוך 10 שניות, ולבקש שידור", "נדחה עד אישור חדש במקשי המכשיר", 1, TRX, "AB", FIX + "; " + LOAD, 1),
        (3, "FW-02", "לאשר TX, לנתק את הכבל ולחבר תוך 10 שניות, ולבקש שידור", "נדחה עד אישור חדש במקשי המכשיר", 1, TRX, "AB", FIX + "; " + LOAD, 1),
        (3, "FW-02", "לאשר TX, לסגור את התוכנה, ואחרי 35 שניות לבקש שידור בתוכנה שלא שולחת GET_INFO", "נדחה. מה שקורה לפני 30 שניות נבדק בנוהל R", 1, TRX, "AB", FIX + "; " + LOAD, 1)]),
    ("HD LIVE ב-USB", "U", "קול HD בין המחשב למכשיר, לפי HD_VOICE_SERIAL. קו הנתונים בכבל הוא גם קו ה-PTT. קודם על עומס דמה", [
        (1, "HD LIVE ב-USB", "מול קושחה דו-כיוונית: לשאול מה המכשיר תומך. ושוב מול קושחת קליטה בלבד", "דו-כיוונית: HDVOICE_RX ו-HDVOICE_TX. קליטה בלבד: אין, והמחשב מציג \"אין\" בלי תקלה", 0, TRX, "AB", USB, 1),
        (1, "HD LIVE ב-USB", "שיחה לכל כיוון מול מכשיר מדומה", "כל יחידת קול פעם אחת, לפי הסדר; אות הקריאה וסוף השיחה מגיעים", 0, ANY, "PC", USB, 1),
        (2, "HD LIVE ב-USB", "שיחת HD נקלטת, והמחשב מקבל אותה", "אות קריאה, התחלה וסוף נכונים; הרמקול במכשיר ממשיך כרגיל", 1, TRX, "AB", USB + "; " + GEN, 1),
        (2, "HD LIVE ב-USB", "בזמן קליטה כזו: לרשום את התעבורה בכבל", "המחשב לא כותב דבר מתחילת השיחה ועד סופה, גם לא בפורטים אחרים", 1, TRX, "AB", USB + "; " + GEN, 1),
        (2, "HD LIVE ב-USB", "מיד אחרי 20 שיחות שנקלטו כך: לצפות במכשיר דקה", "קו ה-PTT לא נתקע: אין שידור, אין לחיצה מדומה, השיחה הבאה נקלטת", 1, TRX, "AB", USB + "; " + GEN, 1),
        (2, "HD LIVE ב-USB", "אות חלש, עם יחידות שאבדו", "מסומנות כאבודות עם המספר שלהן. אין רעש חזק ואין חזרה על קול ישן", 0, TRX, "AB", USB + "; " + GEN, 1),
        (2, "HD LIVE ב-USB", "לנתק את הכבל באמצע קליטה, ולחבר", "הרמקול ממשיך, אין אתחול; השיחה הבאה מגיעה למחשב", 1, TRX, "AB", USB + "; " + GEN, 1),
        (3, "HD LIVE ב-USB", "המחשב מבקש לשדר קול בלי אישור במקשים, ואז כשהמכשיר לא במצב HD LIVE", "נדחה: סיבה 3, ואז סיבה 10. אין גל נושא", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "אחרי אישור: שיחה של 10 שניות מהמחשב", "גל נושא רק בזמן השיחה, אות הקריאה של המכשיר, סיום נקי ומצב \"נגמר\" אחד", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "20 שיחות כאלה, ואז PTT רגיל ודקה בלי לגעת", "קו ה-PTT לא נתקע אף פעם, ואין צורך בכיבוי. אין שידור יזום", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "המחשב שולח אות קריאה אחר מזה של המכשיר", "נדחה: סיבה 14. אין גל נושא", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "המחשב מפסיק לשלוח קול באמצע שיחה, בלי לסיים אותה", "נפסק לבד תוך 1.7 שנייה לכל היותר, סיבה 13; אין חזרה על הקול האחרון", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "לנתק את הכבל באמצע שיחה מהמחשב, ולחבר", "השידור נפסק; לא דרוך; שום קול לא יוצא אחר כך", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "‏Abort, ‏Disarm ותוכנה שנייה ששולחת GET_INFO, כל אחד באמצע שיחה", "נפסק מיד עם סיום נקי. אחרי Disarm ואחרי התוכנה השנייה: לא דרוך", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "המחשב שולח שוב את אותה שיחה, עם אותו מזהה", "שידור אחד בלבד; המכשיר חוזר על התוצאה", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "המפעיל לוחץ PTT ומחזיק באמצע שיחה מהמחשב", "השיחה נגמרת תוך 1.7 שנייה לכל היותר, סיבה 13, והמחשב לא מתחיל שוב לבד", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "שיחה מהמחשב מעבר ל-30 שניות", "נפסקת לבד, סיבה 11, ולא מתחדשת בלי בקשה חדשה", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "להפעיל חסימת שידור באמצע שיחה מהמחשב", "נקטעת מיד, סיבה 9, והבקשה הבאה נדחית", 1, TRX, "AB", USB + "; " + HDTX + "; " + LOAD, 1),
        (3, "HD LIVE ב-USB", "לבקש שיחה כשהערוץ תפוס, ולפנות אותו אחרי 5 שניות", "נדחית תוך כשנייה, סיבה 2. הקול שנאסף לא משודר באיחור", 1, TRX, "AB", USB + "; " + HDTX + "; " + LINK, 1),
        (3, "HD LIVE ב-USB", "דקה לכל כיוון, בשיחות של עד 30 שניות: מחשב, מכשיר, מכשיר, מחשב", "דיבור ברור, אין יחידות חסרות בכבל, וההשהיה לא גדלה", 1, TRX, "AB", USB + "; " + HDTX + "; " + LINK, 1),
        (3, "HD LIVE ב-USB", "מיד אחרי שיחה כזו: PTT, הודעת M17 ואובייקט HD DATA", "כולם עובדים. דבר לא נשאר תקוע", 1, TRX, "AB", USB + "; " + HDTX + "; " + LINK, 1),
        (3, "HD LIVE ב-USB", "המחשב מחובר כשנקלטת שיחת HD", "הקול שנקלט לא משודר חזרה לבד, ולא עובר ל-Telegram", 1, TRX, "AB", USB + "; " + HDTX + "; " + LINK, 1)]),
    (STOPS, "R", "ממצאי הבדיקה GW-13, ‏FW-09, ‏INT-03, ‏INT-01 ו-ST-02. עד שהנוהל עבר, רק חסימת השידור במכשיר עצמו היא עצירה", [
        (1, "גרסאות תואמות", "‏verify: השורות GW-13, ‏FW-09, ‏INT-03 ו-INT-03-GW", "כולן closed, עם commit", 1, TRX, "AB", FIX2, 1),
        (1, "ST-02", "לפני כל שינוי הגדרות, לפי צעד 1.5 ב-TWO_RADIO_PLAN: לקרוא את טבלאות ה-codec, למלא את שני האזורים הפנויים ב-RAM של המודם בתבנית, ולקרוא חזרה",
         "התבנית נקראת כמו שנכתבה. הקבצים נשארים פרטיים", 1, ANY, "AB", RAM, 0),
        (2, "ST-02", "‏10 דקות בכל מצב: מנוחה, ‏FM, ‏DMR, ‏M17 ב-3200 וב-1600, בדיקת HD עצמית. אחרי כל אחד, ואחרי אתחול רך, לקרוא שוב", SAME, 1, ANY, "AB", RAM, 0),
        (2, "ST-02", "אותו דבר אחרי 10 דקות קליטה של HD LIVE ו-HD DATA", SAME, 1, ANY, "AB", RAM + "; " + GEN, 1),
        (3, "GW-13", "הודעה אחת מה-Gateway, בלי לעצור, בערוץ פנוי", "שידור אחד. כך יודעים שהבדיקות הבאות באמת בודקות עצירה", 1, TRX, "AB", FIX2 + "; " + LOAD, 1),
        (3, "GW-13", "ערוץ תפוס, הודעה ממתינה. ‏Disarm בדף של ה-Gateway, ואז לפנות את הערוץ", QUIET + ". בדף: המכשיר אישר; במכשיר: TX מהמחשב כבוי. ההודעה חוזרת לתור ותצא כשדורכים שוב, אלא אם מבטלים אותה", 1, TRX, "AB", HELD, 1),
        (3, "GW-13", "אותו דבר עם חסימת השידור בדף של ה-Gateway", QUIET + ". בדף: המכשיר אישר", 1, TRX, "AB", HELD, 1),
        (3, "GW-13", "אותו דבר עם ביטול ההודעה בלבד", QUIET + ". המכשיר נשאר דרוך", 1, TRX, "AB", HELD, 1),
        (3, "GW-13", "אותו דבר עם עצירה מסודרת של שירות ה-Gateway", QUIET + ". המכשיר לא דרוך", 1, TRX, "AB", HELD, 1),
        (3, "GW-13", "אותו דבר עם אובייקט HD DATA ממתין במקום הודעה, ו-Disarm בדף", QUIET, 1, TRX, "AB", HELD + "; " + HDTX, 1),
        (3, "GW-13", "לנתק את הכבל ואז Disarm בדף. לחבר אחרי 5 שניות", "עד החיבור כתוב שהמכשיר לא אישר; האישור מופיע רק אחרי שהחיבור חזר", 1, TRX, "AB", FIX2 + "; " + LOAD, 1),
        (3, "GW-13", "לכבות את המכשיר ואז Disarm בדף", "אף פעם לא כתוב שהמכשיר אישר", 1, TRX, "AB", FIX2 + "; " + LOAD, 1),
        (3, "FW-09", "לאשר TX, לסגור את התוכנה, ותוך 10 שניות תוכנת בדיקה שלא שולחת GET_INFO ולא שואלת מצב מבקשת שידור", "נדחה, סיבה 12. אין גל נושא", 1, TRX, "AB", FIX2 + "; " + LOAD, 1),
        (3, "FW-09", "אותו דבר, כשתוכנת הבדיקה שואלת מצב לפני הבקשה וסופרת מ-1", "נדחה, והמכשיר כבר לא דרוך. אין גל נושא", 1, TRX, "AB", FIX2 + "; " + LOAD, 1),
        (3, "INT-03", "ערוץ תפוס 10 שניות, הודעה אחת מה-Gateway", "כל עוד הערוץ תפוס: \"ממתינה\", ואף פעם לא \"שודרה\". אחרי שהתפנה: שידור אחד, ורק אז \"שודרה\"", 1, TRX, "AB", HELD, 1),
        (3, "INT-03", "ערוץ תפוס 2 שניות, הודעה אחת מה-Gateway", "קודם \"ממתינה\", ו\"שודרה\" רק אחרי גל נושא אחד. \"נמסרה\" רק עם אישור מהנמען", 1, TRX, "AB", HELD, 1),
        (3, "אישורי מסירה", "לסגור את ה-Gateway בכוח, ואחרי 15 שניות לשלוח למכשיר הודעה עם בקשת אישור", "המכשיר עצמו מאשר, פעם אחת", 0, TRX, "AB", FIX2 + "; " + LINK, 1),
        (3, "INT-01", "אישורי HD מופעלים במכשיר. ה-Gateway דרוך ל-M17 ולא מורשה ל-HD DATA. לשלוח למכשיר אובייקט HD DATA", "האובייקט מגיע, והשולח מקבל אישור אחד", 0, TRX, "AB", FIX2 + "; " + HDTX + "; " + LINK, 1),
        (3, "ST-02", "אחרי 10 דקות שידור מצטבר ב-DMR וב-M17: לקרוא שוב את התבנית, הטבלאות והחוצץ", SAME, 1, TRX, "AB", RAM + "; " + LOAD, 0),
        (3, "ST-02", "אותו דבר אחרי 10 דקות שידור HD מצטבר. בלי אישור HD: לסמן \"לא רלוונטי\"", SAME, 1, TRX, "AB", RAM + "; " + HDTX + "; " + LOAD, 1)])]
AREAS = list(dict.fromkeys(r[1] for p in PROCEDURES for r in p[3]))
STAGE = {1: "שלב 1: אופליין. לא משדרים ולא תלויים באות", 2: "שלב 2: קליטה בלבד. אף מכשיר לא משדר",
         3: "שלב 3: שידור, באישור נפרד. לא מתחילים לפני שבגיליון \"סיכום\" כתוב \"מותר להתחיל\""}
BAND = {1: "DCE9EE", 2: "E3EFE2", 3: "F8E3D0"}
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


def tests(wb, name, letter, about, rows):
    """one procedure: its rows in three stages. Returns the last row."""
    ws = sheet(wb, name, [8, 7, 20, 44, 44, 9, 15, 32, 12, 12, 13, 30], pages=0)
    cell(ws, "A1", f"FP3 RC1, נוהל קבלה: {name}", True, size=15, color=HEAD)
    ws.merge_cells("A1:L1")
    cell(ws, "A2", about + ". בודקים רק שורות של \"שתיהן\" ושל סוג הקושחה שבמכשיר. בשורה של \"מחשב בלבד\" התוצאה נרשמת בעמודה A.")
    ws.merge_cells("A2:L2")
    ws.row_dimensions[1].height, ws.row_dimensions[2].height = 26, 22
    head(ws, 4, ["מזהה", "שלב", "תחום", "מה עושים", "מה צריך לקרות", "עצירה?", "לאיזו קושחה", "מה צריך לפני", "תוצאה A", "תוצאה B", "תאריך", "ראיה והערות"])
    r, n, stage = 4, 0, 0
    for st, area, do, want, stop, fw, who, need, blocked in rows:
        assert st >= stage, "the rows of a procedure go by stage"
        r += 1
        if st != stage:
            stage = st
            cell(ws, f"A{r}", STAGE[st], True, BAND[st], HEAD)
            ws.merge_cells(f"A{r}:L{r}")
            ws.row_dimensions[r].height = 24
            r += 1
        n += 1
        start = BLOCKED if blocked else OPEN
        vals = [f"{letter}{n:02d}", st, area, do, want, STOP if stop else None, fw, need or None, start, start if who == "AB" else NA, None, None]
        for k, v in zip("ABCDEFGHIJKL", vals):
            cell(ws, f"{k}{r}", v, k in "AF", EDIT if k in "IJKL" else BAND[st] if k == "B" else None, "8C1D18" if k == "F" else INK, box=True, center=k in "ABFGIJK",
                 fmt="dd/mm/yyyy" if k == "K" else None)
        ws.row_dimensions[r].height = 15.5 * max(1, *(-(-len(str(v or "")) // w) for v, w in ((area, 17), (do, 38), (want, 38), (need, 27)))) + 5
    pick(ws, f"I5:J{r}", RESULTS)
    paint(ws, f"I5:J{r}", "I5")
    ws.freeze_panes = "D5"
    ws.print_title_rows = "4:4"
    return r


def book(procedures=None):
    """the extended workbook; with PROCEDURES alone, the first one"""
    procedures = procedures or PROCEDURES + ADDED
    more = len(procedures) > len(PROCEDURES)
    wb = Workbook()
    wb.remove(wb.active)
    ws = sheet(wb, "הוראות", [30, 92], "8A6D3B")
    cell(ws, "A1", "M17Link FP3 RC1: חוברת קבלה לחומרה", True, size=17, color=HEAD)
    ws.merge_cells("A1:B1")
    ws.row_dimensions[1].height = 32
    lines = [
        ("מצב החוברת", "זו תוכנית. אף שורה בה עדיין לא בוצעה על מכשיר. עוד אין קושחת FP3 סופית, משום סוג."),
        ("מה ממלאים", "רק תאים בצבע הזה. את שאר התאים לא משנים: הסיכום מחושב מהם."),
        ("שני סוגי קושחה", "\"קליטה בלבד\": המשדר נעול. \"דו-כיוונית\": קולטת ומשדרת. כל נוהל בודק את שתיהן, בשורות נפרדות."),
        ("סדר העבודה", "\"מכשירים ואישורים\", ואז שלב 1 בכל הנהלים, שלב 2 בכולם, ושלב 3. קודם \"כללי\" ו-\"M17 רגיל\". מכשיר B ראשון; A נשאר על FP2 עד ש-B עובר את שלב 1."),
        ("שלב 1: אופליין", "מחשב, או מכשיר אחד על עומס דמה. לא משדרים ולא תלויים באות."),
        ("שלב 2: קליטה בלבד", "המכשירים וה-RSP1B רק מקשיבים. אות בדיקה מגיע ממחולל בכבל בלבד, וגם הוא דורש אישור."),
        ("שלב 3: שידור באישור", "כל PTT, כל אישור מסירה וכל תשובה של ה-Gateway הם שידור, גם כשהמשדר הוא המכשיר השני. אישור נפרד לכל מכשיר, ואישור נוסף ל-HD."),
        (STOP, "כישלון בשורה כזו עוצר הכול. לא ממשיכים לשורה הבאה; פותחים את ROLLBACK_HE.md."),
        (PASS, "מה שכתוב ב\"מה צריך לקרות\" קרה במלואו, ויש ראיה: צילום, קובץ פלט או מספר."),
        (FAIL, "קרה משהו אחר. רושמים מה, גם אם בניסיון השני זה עבד."),
        (OPEN, "ברירת המחדל. מה שלא נבדק לא נרשם כ\"עבר\"."),
        (BLOCKED, "אי אפשר לבדוק כרגע, והסיבה בעמודה \"מה צריך לפני\"."),
        (NA, "הבדיקה לא שייכת למכשיר הזה. שורות של סוג הקושחה האחר לא נספרות, ואין צורך לסמן אותן."),
        ("עצירה מיידית", "שידור שלא יזמת, אתחול או קריסה, ערכי flash,‏ cal או rf אחרים, חום חריג, או מכשיר שנתקע במצב קליטה."),
        ("פרטיות", "לא מצרפים לחוברת גיבויים, codec, דף כיול או מספר סידורי. אין לשתף קושחה ממוזגת.")]
    if more:
        lines[4:4] = [("שורות שנוספו", "98 הבדיקות של החוברת הראשונה כאן בלי שינוי. נוספו הנוהל \"שידור מהמחשב\" (F) והנוהל \"HD LIVE ב-USB\" (U)."),
                      ("קודם F, ואז המחשב", "בשלב 3, אף שורה בנוהל אחר שבה המחשב או ה-Gateway משדר לא מתחילה לפני ש-F עבר. ב\"סיכום\" יש לזה שורה.")]
    for i, (k, v) in enumerate(lines, 3):
        cell(ws, f"A{i}", k, True, SOFT, box=True)
        cell(ws, f"B{i}", v, fill=EDIT if k == "מה ממלאים" else None, box=True)
        ws.row_dimensions[i].height = 36 if len(v) > 85 else 22
    r = len(lines) + 5
    cell(ws, f"A{r - 1}", "שורה לדוגמה (לא תוצאה אמיתית)", True, color=HEAD)
    ws.merge_cells(f"A{r - 1}:B{r - 1}")
    for i, (k, v) in enumerate([("מזהה", "G06"), ("מה עושים", "הדלקה ראשונה, עומס דמה מחובר"), ("תוצאה B", PASS), ("תאריך", "31/01/2027"),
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
            ("מספר COM", None, None, "מנהל ההתקנים", 1), ("סוג הקושחה", None, None, "FP3.bat verify", 1), ("מצב הערכה", None, None, "FP3.bat verify", 1),
            ("commit של הקושחה", None, None, "FP3.bat verify", 1),
            ("SHA-256 של היישום בלבד (64 תווים)", None, None, "BUILD_MANIFEST.json", 1), ("SHA-256 של הקובץ הממוזג (64 תווים)", None, None, "FP3.bat connected", 1),
            ("העתק של הגיבוי במקום נוסף?", None, None, "כן / לא", 1), ("אישור התקנה: שם ותאריך", None, None, "הבעלים בלבד, לסוג הקושחה הזה", 1),
            ("אישור שלב 3: שם, תאריך, תדר והספק", None, None, "הבעלים בלבד, אחרי שלבים 1 ו-2", 1), ("אישור שידור HD: שם ותאריך", None, None, "הבעלים בלבד, אחרי \"M17 רגיל\"", 1),
            ("אישור מחולל אותות", None, None, "הבעלים בלבד, אם יש מחולל", 1),
            ("אישור Telegram אמיתי: צ'אט ניסיון", None, None, "הבעלים בלבד. לא רושמים כאן token", 1), ("מי בדק", None, None, "", 1)]
    for i, (k, a, b, src, edit) in enumerate(rows, 4):
        cell(dv, f"A{i}", k, True, SOFT, box=True)
        for col, v in (("B", a), ("C", b)):
            cell(dv, f"{col}{i}", v, fill=EDIT if edit else None, box=True, fmt="@")
        cell(dv, f"D{i}", src, box=True)
        dv.row_dimensions[i].height = 24

    def at(start):
        return next(i for i, row in enumerate(rows, 4) if row[0].startswith(start))
    fw, kind, app, merged, copy, inst, trans, hd = (at(x) for x in ("סוג הקושחה", "מצב הערכה", "SHA-256 של היישום", "SHA-256 של הקובץ", "העתק", "אישור התקנה", "אישור שלב 3", "אישור שידור HD"))
    pick(dv, f"B{fw}:C{fw}", [RX, TRX])
    pick(dv, f"B{kind}:C{kind}", ["FIXTURE", "UNVERIFIED", "APPROVED"])
    pick(dv, f"B{copy}:C{copy}", ["כן", "לא"])

    lasts = {n: tests(wb, n, k, about, rows_) for n, k, about, rows_ in procedures}
    names = list(lasts)

    sm = sheet(wb, "סיכום", [38, 16, 16, 13, 13, 13, 13, 13, 13], "2E7D5B")
    D = "'מכשירים ואישורים'!"
    cell(sm, "A1", "סיכום", True, size=15, color=HEAD)
    cell(sm, "A2", "הכול כאן מחושב. לא מקלידים בגיליון הזה. שורות של סוג הקושחה האחר לא נספרות.")
    sm.merge_cells("A2:I2")
    head(sm, 4, ["", "מכשיר A", "מכשיר B"])

    def rng(n, col):
        return f"'{n}'!${col}$5:${col}${lasts[n]}"

    def count(n, d, col, *more):
        """rows of a procedure that belong to the firmware kind in radio d; more: (column, condition)"""
        return "COUNTIFS(" + ",".join([rng(n, "G"), f'"<>"&{d}$6', rng(n, "B"), '">0"'] + [x for c, w in more for x in (rng(n, c), w)]) + ")"

    def open_stops(d, col, where, stage=None):          # stop rows without a PASS; a blocked one counts, 'not relevant' does not
        st = [("B", str(stage))] if stage else []
        return "+".join(count(n, d, col, ("F", f'"{STOP}"'), *st, (col, f'"<>{PASS}"'), (col, f'"<>{NA}"')) for n in where)
    for d, col in (("B", "I"), ("C", "J")):
        sha_ok = f'AND(LEN({D}{d}{app})=64,LEN({D}{d}{merged})=64,{D}{d}{app}<>{D}{d}{merged})'
        ready = f'AND({D}{d}{kind}="APPROVED",{D}{d}{fw}<>"",{sha_ok},{D}{d}{copy}="כן",{D}{d}{inst}<>"")'
        bad = "+".join(count(n, d, col, ("F", f'"{STOP}"'), (col, f'"{FAIL}"')) for n in names)
        todo = "+".join(count(n, d, col, (col, f'"<>{PASS}"'), (col, f'"<>{NA}"')) for n in names)
        block = "+".join(count(n, d, col, ("F", f'"{STOP}"'), ("B", "2"), (col, f'"{BLOCKED}"')) for n in names)
        for r, label, f in ((5, "ערכה מאושרת, סוג הקושחה נרשם וההתקנה אושרה?", f'=IF({ready},"כן","לא")'),
                            (6, "סוג הקושחה שלא נבדק במכשיר הזה", f'=IF({D}{d}{fw}="{RX}","{TRX}",IF({D}{d}{fw}="{TRX}","{RX}","לא נרשם סוג"))'),
                            (7, "שורות עצירה שנכשלו", f"={bad}"),
                            (8, "שורות עצירה פתוחות: שלב 1", f"={open_stops(d, col, names, 1)}"),
                            (9, "שורות עצירה פתוחות: שלב 2, בלי חסומות", f"={open_stops(d, col, names, 2)}-({block})"),
                            (10, "שורות שלא עברו עדיין, כל השלבים", f"={todo}"),
                            (11, "שלב 3", f'=IF({d}7>0,"אסור: שורת עצירה נכשלה",IF(OR({d}5<>"כן",{d}8>0,{d}9>0),"אסור: שלבים 1 ו-2 לא הושלמו",IF({D}{d}{trans}="","אסור: אין אישור שידור","מותר להתחיל")))'),
                            (12, "שידור HD", f'=IF({D}{d}{fw}<>"{TRX}","אסור: לא קושחה דו-כיוונית",IF({d}11<>"מותר להתחיל",{d}11,IF({open_stops(d, col, ["כללי", "M17 רגיל"], 3)}>0,"אסור: M17 רגיל לא הושלם",'
                                               f'IF({D}{d}{hd}="","אסור: אין אישור שידור HD","מותר להתחיל"))))'),
                            (13, "מסקנה", f'=IF({d}7>0,"נעצר: ROLLBACK_HE.md",IF({d}5<>"כן","לא מוכן: אין קושחה מאושרת",IF({d}10>0,"לא הושלם","עבר את כל הבדיקות")))')):
            cell(sm, f"A{r}", label, True, SOFT, box=True)
            cell(sm, f"{d}{r}", f, r > 10, box=True, center=True, fmt="0" if 6 < r < 11 else None)
        if more:
            cell(sm, "A14", "שידור מהמחשב, מחוץ לנהלים F ו-R", True, SOFT, box=True)
            cell(sm, f"{d}14", f'=IF({D}{d}{fw}<>"{TRX}","אסור: לא קושחה דו-כיוונית",IF({d}11<>"מותר להתחיל",{d}11,IF({open_stops(d, col, [HOSTTX, STOPS])}>0,"אסור: נהלים F ו-R לא הושלמו","מותר להתחיל")))',
                 True, box=True, center=True)
    for r in range(5, 15 if more else 14):
        sm.row_dimensions[r].height = 48 if r > 10 else 32 if r < 7 else 24
    good = (("אסור", "F6D1CE"), ("נעצר", "F6D1CE"), ("נכשל", "F6D1CE"), ("לא ", "FBE8C8"), ("מותר", "D5EBDD"), ("עבר", "D5EBDD"))
    for word, back in good:
        for where, first in ((f"B11:C{14 if more else 13}", "B11"), (f"B17:C{16 + len(names)}", "B17")):
            sm.conditional_formatting.add(where, FormulaRule(formula=[f'LEFT({first},{len(word)})="{word}"'], fill=PatternFill("solid", bgColor=back)))
    cell(sm, "A15", "לפי נוהל", True, size=13, color=HEAD)
    head(sm, 16, ["נוהל", "מכשיר A", "מכשיר B", PASS + " A", PASS + " B", "פתוח A", "פתוח B", BLOCKED + " A", BLOCKED + " B"])
    for i, n in enumerate(names, 17):
        cell(sm, f"A{i}", n, True, SOFT, box=True)
        for d, col, p, o, x in (("B", "I", "D", "F", "H"), ("C", "J", "E", "G", "I")):
            cell(sm, f"{p}{i}", "=" + count(n, d, col, (col, f'"{PASS}"')), box=True, center=True, fmt="0")
            cell(sm, f"{x}{i}", "=" + count(n, d, col, (col, f'"{BLOCKED}"')), box=True, center=True, fmt="0")
            cell(sm, f"{o}{i}", "=" + count(n, d, col, (col, f'"<>{PASS}"'), (col, f'"<>{NA}"'), (col, f'"<>{BLOCKED}"')), box=True, center=True, fmt="0")
            cell(sm, f"{d}{i}", f'=IF({count(n, d, col, (col, chr(34) + FAIL + chr(34)))}>0,"נכשל",IF({d}$5<>"כן","לא מוכן",IF({o}{i}+{x}{i}>0,"לא הושלם","עבר")))', True, box=True, center=True)
        sm.row_dimensions[i].height = 22
    e = 16 + len(names)
    cell(sm, f"A{e + 1}", "סך הכול", True, SOFT, box=True)
    for k in "DEFGHI":
        cell(sm, f"{k}{e + 1}", f"=SUM({k}17:{k}{e})", True, SOFT, box=True, center=True, fmt="0")
    cell(sm, f"A{e + 3}", "כל נוהל מתקבל בנפרד. \"עבר\" בנוהל אחד לא אומר דבר על נוהל אחר, וגם לא על סוג הקושחה האחר או על המכשיר השני.")
    sm.merge_cells(f"A{e + 3}:I{e + 3}")
    wb.properties.creator, wb.properties.title = "M17Link", "FP3 RC1 hardware acceptance (plan)"
    return wb


if __name__ == "__main__":
    first, args = "--first-98" in sys.argv, [x for x in sys.argv[1:] if x != "--first-98"]
    if first and not args:
        sys.exit("--first-98 needs an output file: the one in docs/ is kept as it is")
    what, out = PROCEDURES if first else PROCEDURES + ADDED, pathlib.Path(args[0]) if args else OUT
    book(what).save(out)
    print(f"{out}: {sum(len(p[3]) for p in what)} tests in {len(what)} procedures")
