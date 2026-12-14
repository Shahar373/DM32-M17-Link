# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
# The Hebrew menu strings for RadioFoundry's he.po (Session 3, overlay 0206), as a reviewable table: key -> Hebrew.
# Untranslated keys show the English. Kept untranslated on purpose: M17, FM, DMR, RSSI, GPS, USB, PTT, TX, RX, APRS,
# CAN, OK, callsigns, numbers and units. Leading and trailing spaces belong to the string (the code joins pieces).
#   python3 tools/radio_ui/he_translations.py PO       fills PO's empty msgstr lines for these keys
#   python3 tools/radio_ui/he_translations.py --table  prints the review table (Markdown)
# Phase 11 (overlay 0304): he_phase11.json holds the other strings the m17link-integration build uses (1020 keys,
# docs/phase11/HEBREW_LOCALIZATION.md). It is merged in below; a key in both takes the table's text.
import json
import os
import re
import sys

HE = {
    # Hub and the common titles
    "TITLE_CONTACTS": "אנשי קשר", "TITLE_MESSAGES": "הודעות", "TITLE_RECENT": "אחרונים", "TITLE_CHANNELS": "ערוצים",
    "TITLE_TOOLS": "כלים", "TITLE_SETTINGS": "הגדרות", "TITLE_ZONES": "אזורים", "TITLE_ROAMING": "נדידה",
    "TITLE_POSITION": "מיקום", "TITLE_ABOUT": "אודות", "TITLE_DIAGNOSTICS": "אבחון", "TITLE_EMERGENCY": "חירום",
    "TITLE_VOLUME": "עוצמה", "TITLE_HOTSPOT": "נקודה חמה",
    "HUB_ROW_LAST_CALLER": "המתקשר האחרון", "HUB_ROW_DMR_MESSAGES": "הודעות DMR", "HUB_ROW_M17_MESSAGES": "הודעות M17",
    "HUB_VALUE_NEW": " חדשות", "HUB_VALUE_SCANNING": "סורק",
    # Values
    "VALUE_ON": "פועל", "VALUE_OFF": "כבוי", "VALUE_YES": "כן", "VALUE_NO": "לא", "VALUE_NONE": "אין",
    "VALUE_NEVER": "אף פעם", "VALUE_DEFAULT": "ברירת מחדל", "LANG_VALUE_IN_USE": "בשימוש",
    # Settings
    "SET_ROW_SOUND": "צליל", "SET_ROW_DISPLAY": "תצוגה", "SET_ROW_TALK_LISTEN": "דיבור והאזנה",
    "SET_ROW_PRIVACY": "פרטיות", "SET_ROW_LOCATION": "מיקום", "SET_ROW_CONNECTIONS": "חיבורים",
    "SET_ROW_POWER_SAVING": "חיסכון בסוללה", "SET_ROW_KEYS": "מקשים", "SET_ROW_MY_RADIO": "המכשיר שלי",
    "SET_ROW_SIGNALING_TONES": "צלילי איתות", "SET_ROW_ADVANCED": "מתקדם", "SET_ROW_DATA_SERVICES": "שירותי נתונים",
    "SET_ROW_DMR_ID_AND_NAME": "מזהה DMR ושם", "SET_ROW_FACTORY_RESET": "איפוס להגדרות היצרן",
    "SET_ROW_CRASH_LOG": "יומן קריסות", "SET_ROW_FREQ_TRIM": "כיול תדר",
    "SET_LABEL_LANGUAGE": "שפה", "SET_LABEL_BRIGHTNESS": "בהירות", "SET_LABEL_BACKLIGHT_DIM_OFF": "עמעום תאורה",
    "SET_LABEL_THEME": "ערכת צבעים", "SET_LABEL_HIGHLIGHT_COLOR": "צבע הדגשה", "SET_LABEL_FILLED_STATUS_BAR": "שורת מצב מלאה",
    "SET_LABEL_LARGE_TEXT": "טקסט גדול", "SET_LABEL_HINT_ROW": "שורת רמזים",
    "SET_LABEL_KEY_TONES": "צלילי מקשים", "SET_LABEL_TONE_VOLUME": "עוצמת צלילים", "SET_LABEL_TALK_PERMIT_TONE": "צליל היתר דיבור",
    "SET_LABEL_CALL_END_TONE": "צליל סיום שיחה", "SET_LABEL_BATTERY_TONE": "צליל סוללה", "SET_LABEL_TX_DENIED_TONE": "צליל TX נדחה",
    "SET_LABEL_MESSAGE_TONE": "צליל הודעה", "SET_LABEL_VIBRATE": "רטט", "SET_LABEL_VOICE_PROMPTS": "הודעות קוליות",
    "SET_LABEL_AUTO_LOCK": "נעילה אוטומטית", "SET_LABEL_AUTO_POWER_OFF": "כיבוי אוטומטי",
    "SET_LABEL_LOW_BATTERY_WARNING": "אזהרת סוללה חלשה", "SET_LABEL_LONG_PRESS_TIME": "זמן לחיצה ארוכה",
    "SET_LABEL_KEY_REPEAT": "חזרת מקש", "SET_LABEL_MIC_GAIN": "הגבר מיקרופון", "SET_LABEL_TX_TIMEOUT": "הגבלת זמן TX",
    "SET_LABEL_DEFAULT_SQUELCH": "השתקה כברירת מחדל", "SET_LABEL_DEFAULT_POWER": "הספק כברירת מחדל",
    "SET_LABEL_SEND_POSITION": "שליחת מיקום", "SET_LABEL_POSITION_FORMAT": "תבנית מיקום",
    "SET_LABEL_POSITION_SOURCE": "מקור מיקום", "SET_LABEL_FIXED_POSITION": "מיקום קבוע",
    "WORD_KEY_LOCK": "נעילת מקשים",
    # Tools
    "TOOLS_ROW_USB_NETWORK": "רשת USB", "TOOLS_ROW_M17_APPS": "יישומי M17 וקישור", "TOOLS_ROW_M17_HOST_LINK": "קישור M17 למחשב",
    # Contacts and DMR messages
    "CONTACT_ROW_NEW": "איש קשר חדש", "MSG_ROW_WRITE": "כתיבה...", "MSG_TITLE_TO": "אל",
    "MSG_ROW_NEW_M17": "הודעת M17 חדשה", "MSG_ROW_NEW_APRS": "הודעת APRS חדשה", "MSG_ROW_FULL_MESSAGE": "ההודעה המלאה",
    "MSG_ROW_CALL": "שיחה", "MSG_ROW_DELETE": "מחיקה",
    # Hints (OK and the key names stay)
    "HINT_BACK": "חזרה", "HINT_OK_CHOOSE_BACK": "OK בחירה  חזרה", "HINT_OK_PICK_BACK": "OK בחירה  חזרה",
    "HINT_OK_EDIT_BACK": "OK עריכה  חזרה", "HINT_OK_CHANGE_BACK": "OK שינוי  חזרה",
    "HINT_OK_CHOOSE_MORE_BACK": "OK בחירה  # עוד  חזרה", "HINT_OK_CHOOSE_BACK_CANCELS": "OK בחירה  חזרה ביטול",
    "HINT_OK_PICK_FIND_BACK": "OK בחירה  0-9 חיפוש  חזרה",
    "HINT_0_9_PICK_BACK": "0-9 בחירה  חזרה", "HINT_1_5_PICK_BACK": "1-5 בחירה  חזרה", "HINT_1_8_OPEN_BACK": "1-8 פתיחה  חזרה",
    "HINT_1_7_OPEN_BACK": "1-7 פתיחה  חזרה", "HINT_1_6_PICK_BACK": "1-6 בחירה  חזרה", "HINT_1_4_PICK_BACK": "1-4 בחירה  חזרה",
    "HINT_1_3_PICK_BACK": "1-3 בחירה  חזרה", "HINT_1_7_PICK_BACK": "1-7 בחירה  חזרה", "HINT_0_9_OPEN_BACK": "0-9 פתיחה  חזרה",
    "HINT_FIND_OK_PICK_BACK": "0-9 חיפוש  OK בחירה  חזרה", "HINT_TYPE_OK_EDIT_SAVE_BACK": "0-9 הקלדה  OK עריכה/שמירה  חזרה",
    "HINT_OK_CHANGE_HOLD_OK_SAVE": "{OK שינוי  החזקת OK שמירה  חזרה|OK שינוי  החזקת OK שמירה}",
    # M17 link rows
    "M17L_ROW_REMOTE": "TX מרחוק", "M17L_ROW_COMM_MODE": "מצב M17", "M17L_ROW_CODEC": "הקודק של הקול שלי",
    "M17L_ROW_DISARM": "ביטול TX של המחשב", "M17L_ROW_ANSWER": "מענה למחשב", "M17L_ROW_TNC": "קישור המחשב משמש ל",
    # M17 messages: states and toasts
    "M17A_ST_QUEUED": "ממתינה ל-PTT", "M17A_ST_SENDING": "נשלחת", "M17A_ST_SENT": "נשלחה", "M17A_ST_DELIVERED": "נמסרה",
    "M17A_ST_FAILED": "לא נשלחה", "M17A_TOAST_LIMIT": "הטקסט ארוך מדי. המגבלה בבתים היא ",
    # Phase 9 (message size limits, SMS without a receipt, cut messages)
    "M17A_TOAST_LONG_VOICE": "קול נושא 80 בתים לכל היותר. בחרו מסירה עכשיו כנתונים כדי לשלוח כ-SMS",
    "M17A_TOAST_LONG_CONFIRM": "מעל 80 בתים נשלחת כ-M17 SMS ללא אישור מסירה. בחרו שליחה שוב כדי לשלוח",
    "M17A_BODY_BYTES": " בתים",
    "M17A_BODY_LONG": "מעל 80 בתים נשלחת כ-M17 SMS, ללא אישור מסירה.",
    "M17A_MARK_CUT": "קטועה ", "M17A_MARK_SMS": "SMS ",
    "M17A_READ_CUT": "סוף ההודעה חסר, כי היא ארוכה ממה שהמכשיר שומר.",
    "M17A_READ_LONG": "נשלחה כ-M17 SMS כי היא מעל 80 בתים, ולכן לא יגיע אישור מסירה.",
    "M17A_TOAST_BAD_CALL": "זה לא אות קריאה של M17",
    # Notifications
    "M17A_NT_MSG": "הודעה מאת ", "M17A_NT_DELIVERED": "נמסרה אל ", "M17A_NT_FAILED": "לא נשלחה אל ",
    "M17A_NT_BATTERY": "סוללה חלשה", "M17A_NT_HOST_ON": "מחשב חובר", "M17A_NT_HOST_OFF": "מחשב נותק",
    "M17A_NT_XFER": "העברה מהמחשב התחילה", "M17A_NT_XFER_END": "העברה מהמחשב הסתיימה", "M17A_NT_CLEAR": "ניקוי הרשימה",
    "M17A_NT_CLEARED": "הרשימה נוקתה", "M17A_NT_RADIO": "מכשיר: ", "M17A_NT_TX": "משדר", "M17A_NT_IDLE": "פנוי",
    "M17A_NT_RX": "קולט", "M17A_NT_PC": ". מחשב: ", "M17A_NT_LINKED": "מקושר", "M17A_NT_UNLINKED": "לא מקושר",
    "M17A_NT_XFER_NOW": ", העברה עם ", "M17A_NT_XFER_FRAMES": " מסגרות ממתינות", "M17A_TITLE_NOTICES": "התראות",
    "M17A_EMPTY_NOTICES": "אין עדיין",
    # Link quality
    "M17A_LQ_NO_DATA": "אין נתונים", "M17A_LQ_BODY": "הקליטה של כל תחנה, כפי שהמכשיר מדד אותה. המרחק אינו מוערך.",
    "M17A_TITLE_LINKQ": "איכות קישור", "M17A_EMPTY_STATIONS": "לא נקלטו דיווחים עדיין", "M17A_LQ_NR": "לא דווח",
    "M17A_LQ_HEARD": ", נשמעה ", "M17A_AGO": " לפני כן", "M17A_LQ_RSSI": "אות: ", "M17A_LQ_AVG": ", ממוצע אחרון ",
    "M17A_LQ_BITS": "ביטים שתוקנו: ", "M17A_LQ_OF": " מתוך ", "M17A_LQ_LOSS": "מסגרות שאבדו: ",
    "M17A_LQ_MSG_NR": "קליטת ההודעה הזאת: לא דווחה",
    # Messages list and read
    "M17A_ROW_WRITE": "כתיבת הודעה", "M17A_ROW_QUICK": "הודעה מהירה", "M17A_ROW_SENT": "יוצאות",
    "M17A_ROW_STATIONS": "תחנות שנשמעו", "M17A_ROW_SETTINGS": "שיתוף ואישורים", "M17A_ROW_NOTICES": "התראות",
    "M17A_VALUE_NEW_N": " חדשות", "M17A_ROW_LINKQ": "איכות קישור", "M17A_ROW_ALL": "כל ההודעות, M17 ו-DMR",
    "M17A_VALUE_NEW": "חדשה", "M17A_BODY_INBOX": "נכנסות ", "M17A_BODY_UNREAD": ", לא נקראו ",
    "M17A_BODY_RAM": "נשמר עד כיבוי (RAM)", "M17A_TITLE_MSGS": "הודעות", "M17A_ROW_RESEND": "שליחה חוזרת",
    "M17A_ROW_REPLY": "תשובה", "M17A_ROW_REPLY_QUICK": "תשובה מהירה", "M17A_ROW_DELETE": "מחיקה",
    "M17A_ROW_WRITE_TO": "כתיבה לתחנה הזאת", "M17A_TOAST_RESENT": "נשלחת שוב",
    "M17A_TOAST_NO_RESEND": "לא עכשיו: היא בדרך או שנמסרה", "M17A_TOAST_DELETED": "נמחקה",
    "M17A_GONE": "ההודעה הזאת כבר לא קיימת", "M17A_TO": "אל ", "M17A_FROM": "מאת ", "M17A_VIA_VOICE": ", בקול",
    "M17A_VIA_SMS": ", M17 SMS", "M17A_VIA_PACKET": ", חבילה", "M17A_STATUS": "מצב ", "M17A_TITLE_READ": "הודעה",
    "M17A_IA_EMPTY": "אין הודעות", "M17A_TITLE_ALL": "כל ההודעות", "M17A_HINT_ALL": "OK פתיחה  # M17/DMR  חזרה",
    "M17A_TITLE_SENT": "יוצאות", "M17A_EMPTY_SENT": "עוד לא נשלח דבר",
    # Write
    "M17A_ROW_TO": "אל", "M17A_EVERYONE": "כולם", "M17A_ROW_TEXT": "טקסט", "M17A_ROW_DELIVERY": "מסירה",
    "M17A_DELIVERY_VOICE": "עם ה-PTT הבא שלי", "M17A_DELIVERY_PACKET": "עכשיו, כנתונים", "M17A_ROW_ROUTE": "שליחה",
    "M17A_ROUTE_VOICE": "עם ה-PTT הבא שלי", "M17A_ROUTE_PACKET": "עכשיו, כחבילה", "M17A_ROW_RECEIPT": "בקשת אישור מסירה",
    "M17A_VALUE_YES": "כן", "M17A_VALUE_NO": "לא", "M17A_ROW_SEND": "שליחה", "M17A_TOAST_EMPTY": "קודם כותבים את הטקסט",
    "M17A_TOAST_NOT_M17": "צריך ערוץ M17 ואות קריאה", "M17A_TOAST_NOT_SENT": "לא נשלחה: המכשיר סירב (יוצאות > שליחה חוזרת)",
    "M17A_TOAST_QUEUED": "תצא עם ה-PTT הבא ב-1600", "M17A_TOAST_SENDING": "שולח", "M17A_TITLE_WRITE": "כתיבה",
    "M17A_BODY_VOICE": "נוסעת בחצי הנתונים של שידור הקול הבא שלך ב-M17 1600.",
    "M17A_BODY_PACKET": "חבילה עכשיו, אחרי בדיקה שהערוץ פנוי. טקסט פשוט בלי אישור מסירה הוא M17 SMS.",
    # The keypad editor
    "M17A_IN_LABEL_QUICK": "התשובה המהירה שלי", "M17A_IN_LABEL_TO": "אל: ", "M17A_IN_LAYOUT_B": "מקלדת B (טלפון)",
    "M17A_IN_LAYOUT_A": "מקלדת A (אלפבית)", "M17A_IN_UNIT_LEFT": " נותרו  ", "M17A_IN_UNIT_LINE": " שורה",
    "M17A_IN_UNIT_LINES": " שורות", "M17A_IN_HINT_QK": "OK שמירה  חזרה מחיקה  # שפה",
    "M17A_IN_HINT": "{OK סיום  חזרה מחיקה  # שפה  * מהיר|OK סיום  # שפה  * מהיר}", "M17A_IN_TOAST_CLEARED": "הטקסט נוקה",
    "M17A_IN_TOAST_CANCELLED": "השינויים לא נשמרו", "M17A_IN_TOAST_FULL": "ההודעה מלאה",
    "M17A_IN_TOAST_NO_ROOM": "התשובה הזאת לא נכנסת בהודעה", "M17A_ROW_TYPE_CALL": "הקלדת אות קריאה",
    "M17A_EVERYONE_ALL": "כולם (ALL)", "M17A_TITLE_TO": "שליחה אל",
    # Quick replies
    "M17A_QA_SAVED": "התשובה נשמרה", "M17A_QA_COPY": "העתקה לתשובות שלי", "M17A_QA_EDIT": "עריכה", "M17A_QA_UP": "הזזה למעלה",
    "M17A_QA_TOP": "הזזה לראש", "M17A_QA_DELETE": "מחיקה", "M17A_QA_RESTORE": "שחזור התשובות שלי",
    "M17A_QA_TOO_LONG": "ארוך מדי לתשובה שמורה", "M17A_QA_NO_ROOM": "אין מקום פנוי: קודם מוחקים תשובה",
    "M17A_QA_COPIED": "הועתקה", "M17A_QA_RESTORED": "התשובות שוחזרו", "M17A_QA_BUILTIN": " בתים, מובנית",
    "M17A_QA_MINE": " בתים, שלי", "M17A_TITLE_QA": "תשובה", "M17A_TITLE_QUICK": "הודעה מהירה",
    "M17A_HINT_QUICK": "OK שימוש  # שינוי  חזרה",
    # Sharing settings
    "M17A_TITLE_STATIONS": "תחנות שנשמעו", "M17A_SET_LOC": "שיתוף המיקום שלי", "M17A_SET_BAT": "שיתוף הסוללה שלי",
    "M17A_SET_RECEIPTS": "שליחת אישורי מסירה", "M17A_SET_ASK": "בקשת אישורי מסירה", "M17A_SET_KEYPAD": "מקלדת עברית",
    "M17A_SET_KEYPAD_B": "B, טלפון", "M17A_SET_KEYPAD_A": "A, אלפבית", "M17A_SET_FINALS": "סופיות אוטומטית",
    "M17A_SET_NOTICES": "התראות", "M17A_SET_NOTICES_LIST": "רשימה בלבד", "M17A_SET_NOTICES_POP": "חלון ורשימה",
    "M17A_SET_ROUTE": "שליחה", "M17A_TITLE_SET": "שיתוף",
    # M17 apps, health
    "M17A_ROW_MESSAGES": "הודעות", "M17A_ROW_LT": "בדיקת קישור", "M17A_ROW_HEALTH": "מצב המכשיר",
    "M17A_ROW_SCOPE": "סורק (RX בלבד)", "M17A_VALUE_ON": "פועל", "M17A_VALUE_TRIAL_OFF": "כבוי (ניסיון)",
    "M17A_TITLE_LT": "בדיקת קישור", "M17A_TITLE_HEALTH": "מצב המכשיר", "M17A_TITLE_SCOPE": "סורק תדרים",
    "M17A_TOAST_FROM": "הודעה מאת ", "M17A_TOAST_DELIVERED_TO": "נמסרה אל ", "M17A_TOAST_NOT_SENT_TO": "לא נשלחה אל ",
    "M17A_LTA_YES": "כן, לשדר", "M17A_LTA_NO": "לא נשלח דבר", "M17A_TITLE_LTA": "לשדר?",
    # Home (C and D)
    "M17H_HOME_VD1600": "קול + נתונים 1600", "M17H_HOME_V3200": "קול 3200", "M17H_HOME_RX_ONLY": "RX בלבד",
    "M17H_HOME_HOST_TX": "TX מחשב חמוש", "M17H_HOME_NEW1": " הודעה חדשה", "M17H_HOME_NEWN": " הודעות חדשות",
    "M17H_HOME_SHIFT": "היסט", "M17H_HOME_MODE": "מצב", "M17H_HOME_BATT": "סוללה", "M17H_HOME_TX_LOCAL": "PTT מקומי",
    "M17H_HOME_HOST": "מחשב", "M17H_HOME_HOST_RTX": "מקושר, TX מרחוק פועל", "M17H_HOME_HOST_ON": "מקושר",
    "M17H_HOME_HOST_OFF": "לא מקושר", "M17H_HOME_NEW_OF": " חדשות מתוך ", "M17H_HOME_MSGS": "הודעות",
    "M17H_HOME_HEARD": "נשמע", "M17H_HOME_LINK": "קישור", "M17H_HOME_LINK_NA": "לא זמין", "M17H_HOME_LAST": "נשמע לאחרונה",
    "M17H_HOME_NOBODY": "אף אחד עדיין", "M17H_HOME_NONEW": "אין הודעות חדשות", "M17H_HOME_VD1600_SHORT": "ק+נ 1600",
    "M17H_HOME_V3200_SHORT": "ק 3200", "M17H_HOME_NEW1_D": "הודעה חדשה", "M17H_HOME_NEWN_D": "הודעות חדשות",
    "M17H_HOME_HEARD_D": "נשמע ", "M17H_HOME_SIGNAL_D": "אות ", "M17H_HOME_LINKQ_D": "  קישור ",
    "M17H_HOME_LINK_NR": "לא דווח",
    # Phase 12.2 (overlay 0310): why a message was not sent, waiting for a clear channel, what "sent" means
    "M17A_WHY_BUSY": "הערוץ תפוס",
    "M17A_WHY_IDENTITY": "אין אות קריאה תקין",
    "M17A_WHY_DEST": "יעד לא תקין",
    "M17A_WHY_CONFIG": "הערוץ השתנה",
    "M17A_WHY_INHIBIT": "השידור חסום",
    "M17A_WHY_NOT_NOW": "המכשיר עסוק",
    "M17A_WHY_MODE": "לא במצב M17",
    "M17A_WHY_PREPARE": "לא הוכנה",
    "M17A_WHY_TX_FAILED": "השידור נכשל",
    "M17A_WHY_TIMEOUT": "תם הזמן",
    "M17A_WHY_SLOT": "אחת בכל פעם",
    "M17A_WHY_TOO_LONG": "ארוכה מדי",
    "M17A_WHY_QUEUE": "התור מלא",
    "M17A_WHY_NO_RESULT": "אין תוצאה",
    "M17A_WHY_REFUSED": "נדחתה",
    "M17A_WHYD_BUSY": "הערוץ היה תפוס 5 שניות. לא שודר דבר.",
    "M17A_WHYD_IDENTITY": "אין אות קריאה M17 תקין. יש להגדיר ב-M17Link.",
    "M17A_WHYD_DEST": "כתובת היעד אינה כתובת M17 תקינה.",
    "M17A_WHYD_CONFIG": "הערוץ השתנה לפני שההודעה יצאה.",
    "M17A_WHYD_INHIBIT": "השידור חסום: הגדרה, ערוץ קליטה בלבד או גרסה.",
    "M17A_WHYD_NOT_NOW": "המכשיר לא יכול היה לשדר (PTT, סריקה, מצב אחר או בדיקת שידור).",
    "M17A_WHYD_MODE": "לא בערוץ M17 שיכול לשדר.",
    "M17A_WHYD_PREPARE": "המכשיר לא הצליח להכין אותה.",
    "M17A_WHYD_TX_FAILED": "השידור לא הסתיים.",
    "M17A_WHYD_TIMEOUT": "המכשיר לא סיים בזמן.",
    "M17A_WHYD_SLOT": "הודעה אחרת עדיין נשלחה.",
    "M17A_WHYD_TOO_LONG": "ארוכה מדי לנתיב הזה.",
    "M17A_WHYD_QUEUE": "תור השליחה היה מלא.",
    "M17A_WHYD_NO_RESULT": "אין תוצאה תוך 15 שניות: לא ידוע אם יצאה.",
    "M17A_WHYD_REFUSED": "המכשיר סירב ולא נתן סיבה.",
    "M17A_ST_WAIT_CHANNEL": "ממתין לערוץ",
    "M17A_DET_RESULT": "תוצאה: ",
    "M17A_DET_SENT_BCAST": "שודרה. להודעות לכולם אין אישור מסירה.",
    "M17A_DET_SENT_LOCAL": "שודרה. לא התבקש אישור, ולכן המסירה לא ידועה.",
    "M17A_TOAST_NOT_SENT_WHY": "לא נשלחה: ",
    "M17A_TOAST_RETRY": " (יוצאות > שליחה חוזרת)",
}

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "he_phase11.json"), encoding="utf-8") as _f:
    HE = {**json.load(_f), **HE}


def po_escape(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def fill(path):
    text = open(path, encoding="utf-8").read()
    done = 0
    for key, he in HE.items():
        pat = re.compile(r'(msgctxt "%s"\n(?:msgid .*\n)(?:".*"\n)*)msgstr ""\n' % re.escape(key))
        text, n = pat.subn(lambda m: m.group(1) + 'msgstr "%s"\n' % po_escape(he), text, count=1)
        done += n
    open(path, "w", encoding="utf-8").write(text)
    return done


def table(path):
    from_po = {}
    text = open(path, encoding="utf-8").read()
    for m in re.finditer(r'msgctxt "([^"]+)"\nmsgid "((?:[^"\\]|\\.)*)"', text):
        from_po[m.group(1)] = m.group(2)
    print("| Key | English | Hebrew |")
    print("|---|---|---|")
    for key, he in HE.items():
        print("| `%s` | %s | %s |" % (key, from_po.get(key, "?").replace("|", "\\|"), he.replace("|", "\\|")))


if __name__ == "__main__":
    if sys.argv[1] == "--table":
        table(sys.argv[2])
    else:
        print("filled %d of %d" % (fill(sys.argv[1]), len(HE)))
