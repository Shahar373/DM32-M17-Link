# SPDX-License-Identifier: MIT
"""Hebrew for what the gateway tells a Telegram user (PD-80). Text is chosen from stable codes; the English detail
stays in the logs and on the engineering page. An unknown code is said as such, with the code (HE-2)."""
from __future__ import annotations


def ltr(s) -> str:
    """A callsign, number with unit or command inside a Hebrew sentence keeps its order (U+2066 … U+2069)."""
    return f"\u2066{s}\u2069"


CODES = {
    # why nothing may be transmitted
    "receive_only": "ההגדרה הזו קולטת בלבד", "rx_only": "ההגדרה הזו קולטת בלבד",
    "radio_leased": "כבל הרדיו משוחרר לתוכנה אחרת", "radio_silent": "הרדיו לא עונה",
    "tx_disabled": "השידור כבוי בהגדרות השער", "not_armed": "מנהל עוד לא דרך את השידור", "arm_expired": "דריכת השידור פגה",
    "inhibited": "השידור חסום בשער", "tx_inhibited": "השידור חסום", "device_inhibited": "השידור חסום ברדיו עצמו",
    "budget": "מכסת השידורים לשעה נוצלה", "airtime_budget": "מכסת זמן השידור לשעה נוצלה",
    "device_not_ready": "הרדיו לא מוכן לשדר", "channel_busy": "הערוץ תפוס", "channel_unknown": "מצב הערוץ לא ידוע",
    "channel_stale": "מצב הערוץ לא עדכני", "radio_mode": "הרדיו במצב שאינו מאפשר זאת",
    "radio_not_armed": "הרדיו לא אישר שידור מהמחשב",
    "physical_autonomy_not_authorized": "שידור לא מאויש ברדיו אמיתי אינו מאושר",
    "not_applicable": "לא רלוונטי בסימולציה", "bad_duration": "משך לא תקין", "autonomy_disabled": "מצב אוטונומי כבוי בהגדרות",
    "radio_unavailable": "הרדיו לא זמין", "channel_inconsistent": "הרדיו מדווח מצב ערוץ סותר",
    "gate_error": "בדיקת ההרשאה לשידור נכשלה", "tx_stuck": "שידור קודם לא הסתיים", "prepare_error": "הכנת השידור נכשלה",
    "session_airtime": "מכסת זמן השידור של הסשן נוצלה", "session_voice_admin_only": "בסשן אוטונומי רק מנהל שולח קול",
    "session_voice_limit": "מכסת הקול של הסשן נוצלה",
    # why something was not queued
    "bad_audio": "לא הצלחתי לקרוא את ההקלטה", "bad_callsign": "אות קריאה לא תקין", "bad_destination": "יעד לא תקין",
    "bad_request": "בקשה לא תקינה", "codec_unavailable": "המקודד הדרוש לא מותקן", "codec_missing": "המקודד הדרוש לא מותקן",
    "disk_full": "אין מקום בדיסק של השער", "empty": "אין תוכן לשליחה", "invalid_text": "הטקסט מכיל תווים שלא ניתן לשדר",
    "queue_full": "התור מלא", "station_blocked": "אסור לשלוח לתחנה הזו", "too_large": "הקובץ גדול מדי",
    "too_long": "ארוך מדי", "too_short": "קצר מדי", "unavailable": "לא זמין כעת", "not_found": "לא נמצא",
    "hddata_off": "‏HD DATA כבוי", "hd_live_unavailable": "‏HD LIVE לא זמין", "conflict": "הבקשה מתנגשת בבקשה קודמת",
}

ALERTS = {
    "radio": "תקלה בקשר לרדיו", "radio_leased": "כבל הרדיו משוחרר לתוכנה אחרת", "monitor": "המקלט השני אינו פעיל",
    "tx_inhibited": "השידור חסום", "radio_stop": "הרדיו לא אישר עצירה", "tx_stuck": "שידור לא הסתיים; השידור נעצר",
    "unclean_stop": "הריצה הקודמת לא נסגרה כראוי", "internet": "אין חיבור לאינטרנט", "telegram": "תקלה בחיבור לטלגרם",
    "held": "יש הודעות שמוחזקות לאישור", "delivery_unknown": "יש פריטים שמסירתם לא ידועה",
    "telegram_uncertain": "לא ברור אם הודעות טלגרם נשלחו", "disk": "המקום בדיסק אוזל", "temperature": "המחשב חם מדי",
    "power": "בעיית מתח או האטה במחשב", "battery": "סוללה חלשה", "database": "מסד הנתונים שוחזר מתקלה",
    "tx_budget": "מכסת השידור לשעה נוצלה", "autonomy": "סשן אוטונומי פעיל", "queue_congested": "התור עמוס",
}

RADIO_STATE = {"connected": "מחובר", "idle": "מחובר", "rx": "קולט", "tx": "משדר", "connecting": "מתחבר",
               "reconnecting": "מתחבר מחדש", "degraded": "מקוטע", "unavailable": "לא זמין", "error": "תקלה",
               "stopped": "מנותק", "disconnected": "מנותק"}
INTERNET = {"online": "מחובר", "offline": "מנותק", "unknown": "לא ידוע"}
POSITION = {"valid": "עדכני", "stale": "ישן", "lost": "אבד", "missing": "אין"}
ENDED = {"stopped": "נעצר", "expired": "הזמן נגמר", "radio_down": "הרדיו לא זמין", "tx_failures": "כשלי שידור חוזרים",
         "tx_stuck": "שידור לא הסתיים", "inhibited": "השידור נחסם", "disarmed": "דריכת השידור בוטלה",
         "gateway_stopping": "שירות השער נעצר", "radio_changed": "זהות הרדיו השתנתה", "device_lock_lost": "תוכנה אחרת תפסה את הרדיו",
         "temperature": "המחשב חם מדי", "disk": "אין מקום בדיסק", "clock_jump": "שעון המחשב קפץ",
         "internal_error": "תקלה פנימית", "physical_autonomy_not_authorized": "שידור לא מאויש ברדיו אמיתי אינו מאושר"}


def why(code: str) -> str:
    return CODES.get(code) or f"לא ניתן לבצע (קוד {ltr(code or 'unknown')})"


def alert(code: str) -> str:
    return ALERTS.get(code) or f"התראה (קוד {ltr(code)})"


def radio_state(state: str) -> str:
    return RADIO_STATE.get(state) or f"מצב {ltr(state)}"
