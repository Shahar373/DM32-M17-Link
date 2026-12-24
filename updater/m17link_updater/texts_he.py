# SPDX-License-Identifier: MIT
"""Hebrew text by stable code (PD-80, HEBREW_UX.md). Codes, hashes, port and radio names stay as they are; the UIs
isolate them as left-to-right runs. Safety and recovery texts wait for the owner's review."""

KINDS = {"update": "עדכון קושחה", "recover": "שחזור לאחר תקלה", "restore_stock": "חזרה לקושחת היצרן",
         "config_backup": "גיבוי זיכרון הנתונים", "identify": "זיהוי המכשיר"}

STATES = {"CREATED": "נוצרה משימה", "FETCHED": "הקובץ נטען", "VALIDATED": "הקובץ והתאימות נבדקו", "AUTHORIZED": "קיים אישור להתקנה",
          "LEASED": "היציאה הטורית שמורה לעדכון", "WAIT_POWER": "ממתין להדלקת המכשיר", "IDENTIFIED": "המכשיר זוהה",
          "BACKED_UP": "הקושחה הנוכחית שמורה במחשב", "WRITING": "צורב", "VERIFYING": "מאמת בקריאה חוזרת",
          "WAIT_RESTART": "ממתין לאתחול המכשיר", "CHECKING": "בודק את המכשיר לאחר האתחול", "DONE": "הסתיים",
          "ABORTED": "הופסק. המכשיר לא נכתב", "FAILED": "נכשל", "UNKNOWN": "התוצאה לא ידועה"}

STEPS = {"identify": "מזהה את המכשיר", "backup_read": "קורא את הקושחה הנוכחית", "write": "צורב", "read_back": "קריאה חוזרת",
         "data_backup": "קורא את זיכרון הנתונים", "get_info": "שואל את המכשיר"}

ACTIONS = {"power_on": "ודא שהמכשיר כבוי, שהכבל מחובר עד הסוף ושאף אחד לא לוחץ PTT. עכשיו הדלק את המכשיר.",
           "restart_radio": "כבה את המכשיר והדלק אותו מחדש. בדוק ש־TX inhibit דולק, ואז לחץ „הדלקתי”."}

ERRORS = {
    "tool_unavailable": "כלי הצריבה לא נמצא או שאינו הגרסה הנעוצה.",
    "tool_error": "כלי הצריבה דיווח על תקלה.",
    "tool_crashed": "כלי הצריבה קרס.",
    "port_unavailable": "אי אפשר לפתוח את היציאה הטורית.",
    "port_busy": "היציאה הטורית תפוסה בידי תוכנה אחרת. סגור אותה ונסה שוב.",
    "handover_refused": "ה־Gateway לא שחרר את היציאה (שידור שלא נעצר, או תוכנה אחרת). שום דבר לא נכתב.",
    "handover_unsupported": "ה־Gateway הזה לא יודע להעביר את היציאה. צריך לעדכן את ה־Gateway. שום דבר לא נכתב.",
    "handover_uncertain": "לא ברור אם ה־Gateway שחרר את היציאה. שום דבר לא נכתב. בדוק את מצב ה־Gateway לפני ניסיון נוסף.",
    "handover_unavailable": "ל־Gateway אין כרגע מכשיר טורי להעביר. בדוק את הגדרות הרדיו שלו.",
    "handover_lost": "ההרשאה ליציאה בוטלה לפני שהעדכון התחיל. שום דבר לא נכתב.",
    "lease_busy": "הכבל מושאל כרגע לתוכנה אחרת (למשל CPS). סיים שם ונסה שוב.",
    "port_mismatch": "היציאה שהוגדרה לעדכון אינה היציאה של ה־Gateway. תקן את ההגדרה. שום דבר לא נכתב.",
    "gateway_unreachable": "אין תשובה מה־Gateway, ולכן העדכון לא יתחיל. בדוק שהשירות פועל.",
    "gateway_auth": "ה־Gateway לא קיבל את ההרשאה של שירות העדכון. צריך לבדוק את ה־token.",
    "gateway_bad_answer": "ה־Gateway ענה תשובה לא מובנת. העדכון לא יתחיל.",
    "gateway_error": "תקלה ב־Gateway בזמן בקשת היציאה.",
    "radio_no_answer": "המכשיר לא ענה. כבה אותו, בדוק את הכבל, ונסה שוב.",
    "link_lost": "הקשר למכשיר אבד.",
    "wrong_radio": "המכשיר שעל הכבל אינו המכשיר שנבחר.",
    "unknown_device": "המכשיר שעל הכבל אינו רשום.",
    "ambiguous_device": "אי אפשר להבדיל איזה מכשיר על הכבל.",
    "revision_mismatch": "המכשיר שונה מזה שגובה (bootloader אחר).",
    "incompatible": "הקובץ אינו מתאים למכשיר הזה.",
    "data_format_change": "הגרסה משנה את מבנה זיכרון הנתונים, ואין דרך לשחזר אותו.",
    "not_authorized": "אין אישור שלך להתקנת הקובץ הזה במכשיר הזה.",
    "confirmation_mismatch": "הספרות שהוקלדו אינן הסוף של ה־SHA-256.",
    "package_corrupt": "חבילת הקושחה פגומה.",
    "integrity_mismatch": "הקובץ אינו זה שהחבילה מתארת.",
    "artifact_unknown": "הקובץ אינו במאגר המקומי.",
    "codec_missing": "אין במכשיר codec שלם. נדרשת התקנה ראשונה או שחזור.",
    "codec_changed": "ה־codec שבמכשיר שונה מזה שנרשם למכשיר הזה.",
    "initial_install_required": "במכשיר קושחת היצרן. התקנה ראשונה נעשית בערכת FP3, לא כאן.",
    "no_recovery_image": "אין קובץ שחזור שמור למכשיר הזה.",
    "unresolved_job": "עדכון קודם נקטע אחרי שהצריבה התחילה. בצע שחזור לפני עדכון נוסף.",
    "readback_mismatch": "הקריאה החוזרת אינה זהה למה שנצרב.",
    "post_check_failed": "הצריבה אומתה, אבל בדיקת המכשיר לאחר האתחול נכשלה.",
    "radio_did_not_start": "הצריבה אומתה, אבל דיווחת שהמכשיר לא עלה. אפשר להתקין גרסה קודמת.",
    "cancelled": "בוטל לבקשתך.",
    "cancel_refused_writing": "אי אפשר לבטל בזמן צריבה ואימות.",
    "interrupted": "תוכנת העדכון נעצרה באמצע.",
    "updater_busy": "עדכון אחר כבר רץ.",
    "disk_full": "אין מספיק מקום בדיסק.",
    "backup_invalid": "הגיבוי אינו שלם או אינו עקבי.",
    "source_disabled": "מקור העדכון הזה כבוי.",
    "build_failed": "הבנייה נכשלה.",
    "bad_request": "הבקשה אינה תקינה.",
    "internal": "תקלה בתוכנת העדכון.",
}

COMPAT = {"ok": "מתאים", "incompatible": "לא מתאים לשבבים של המכשיר", "data_format_change": "משנה את מבנה הנתונים"}

LABELS = {"experimental": "ניסיוני", "candidate": "מועמד", "verified": "מאומת"}

RECOVERY = {
    "none": "",
    "untouched": "המכשיר לא נכתב. כבה והדלק אותו, והוא יעלה כרגיל.",
    "recover": "אל תדליק את המכשיר להפעלה רגילה. כבה אותו ובחר „שחזור”: לגרסה שניסית להתקין או לקודמת. "
               "ה־boot ROM וה־bootloader לא נכתבים, ולכן הכבל אמור להמשיך לעבוד.",
    "no_answer": "אם המכשיר לא עונה פעמיים ברצף, עצור והחלף כבל. אל תדליק שוב ושוב.",
    "post_check": "הקושחה נכתבה ואומתה. בדוק את מסך המכשיר; אפשר להתקין את הגרסה הקודמת.",
}

VERIFY = {True: "אומת: כל זיכרון התוכנית נקרא חזרה וזהה למצופה.", False: "לא אומת."}

POST = {"get_info": "המכשיר ענה לאחר האתחול והתשובה תואמת.", "operator": "אישרת שהמכשיר עלה. תשובתו לא נבדקה.",
        "not_checked": "המכשיר לא נבדק לאחר האתחול."}

BACKUP_NONE = "אין גיבוי רשום של זיכרון הנתונים."
BACKUP_NOTE = "גיבוי זיכרון הנתונים קיים מתאריך {date}. שום כלי לא יודע לכתוב אותו בחזרה למכשיר."


def error(code):
    """An unknown code still says something, with the code."""
    return ERRORS.get(code) or f"תקלה לא מוכרת ({code})."
