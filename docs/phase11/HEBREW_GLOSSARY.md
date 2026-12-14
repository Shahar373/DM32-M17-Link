# Hebrew glossary (Phase 11)

These are the terms the radio's Hebrew uses (`core/ui/lang/he.po`, from `tools/radio_ui/he_phase11.json` and the Session 3 table). New strings follow this list. A change to a term goes through this file and the table together, never through one string alone.

## Kept in Latin

Protocol, mode and unit names stay as they are printed on the radio, in manuals and on the air:

M17, FM, DMR, RSSI, GPS, USB, PTT, TX, RX, APRS, CAN, Codec2 / Codec 2, DATA ONLY, MHz, kHz, dBm, BER, CRC, ACK, VFO. Callsigns and numbers stay Latin too.

In a right-to-left line, a value with a unit, such as "-85 dBm" or "433.475 MHz", is one left-to-right run. Home E draws it apart from its label so that the minus sign stays in front of the digits (HEBREW_LOCALIZATION.md).

## Terms

| English | Hebrew | Note |
|---|---|---|
| Host (the computer on USB) | מחשב | "Host TX armed" → "TX מחשב חמוש" |
| Remote TX | TX מרחוק | |
| Callsign | אות קריאה | |
| Dual watch | האזנה כפולה | |
| Transfer | העברה | "Computer transfer started" → "העברה מהמחשב התחילה" |
| Receipt (delivery confirmation) | אישור מסירה | "awaiting receipt" → "ממתין לאישור" |
| Delivery unknown | מסירה לא ידועה | never softened into something that suggests it arrived |
| Quick reply | תשובה מהירה | |
| Inbox / Sent | נכנסות / יוצאות | |
| Conversations | שיחות | |
| Draft | טיוטה | |
| Messages | הודעות | |
| Write message | כתיבת הודעה | |
| Reply | תשובה | |
| Delete / Restore | מחיקה / שחזור | |
| Settings | הגדרות | |
| Back | חזרה | |
| Notifications | התראות | |
| Keypad A (alphabet) / B (phone) | מקלדת A (אלפבית) / B (טלפון) | |
| Stations heard | תחנות שנשמעו | |
| Link quality | איכות קישור | |
| Link test | בדיקת קישור | |
| Signal | אות | |
| Band scope | סורק תדרים | |
| Position | מיקום | |
| Battery low | סוללה חלשה | |
| Power (TX level) | הספק | |
| Volume | עוצמה | |
| Squelch | השתקה | |
| Zone | אזור | |
| Channel | ערוץ | |
| Contacts | אנשי קשר | |
| Talk target | יעד דיבור | |
| Color code | קוד צבע | |
| Timeslot | חריץ זמן | |
| Frequency | תדר | |
| Roaming | נדידה | |
| Hotspot | נקודה חמה | |
| Not in this build | לא בגרסה הזו | |
| Simulation | הדמיה | every simulator-only screen says it |

## Phrasing

- Imperatives are plural and gender-neutral: "נסו שוב", "בחרו".
- A confirmation reads "יש לבחור שוב X כדי ...", e.g. a second Delete.
- A notice that something did not happen says what to do: "ערוץ תפוס: יש לנסות שוב".
- Anything simulated says so in both languages: SIMULATION / Simulation in English, הדמיה in Hebrew (the voice message screen, the simulated received message).
