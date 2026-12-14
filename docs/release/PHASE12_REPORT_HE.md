<!-- SPDX-License-Identifier: MIT -->
# דוח שלב 12: מקלט SDR חי, גשר ל-Telegram ובדיקות שטח

תאריך: 2026-12-14. ענף: `claude/eloquent-meitner-ukhjdw`. בקשת משיכה (טיוטה, לא מוזגה): https://github.com/Shahar373/DM32-M17-Link/pull/2

> **שום דבר בשלב הזה לא רץ מול חומרה.** לא נעשה שימוש ב-RSP1B, ב-Pluto, ב-SDRconnect אמיתי או בשרת Telegram
> אמיתי. לא נצרבה קושחה, לא שודר RF, ואין במקלט שום נתיב שידור. כל אות שנבדק הוא אות מדומה (SYNTHETIC).

תוויות: CROSS_COMPILED, WINDOWS_CI_VERIFIED, HOST_VERIFIED, LIVE_SDR_UNVERIFIED.

## 1. תקציר מנהלים

נבנה מקלט M17 שקולט בלבד ורץ על המחשב. הוא מקבל IQ מ-SDRplay RSP1A או RSP1B דרך SDRconnect, מ-SoapySDR (‏sdrplay או Pluto), מקובץ
SigMF או מאות מדומה.

**מה המקלט מפענח.** הודעות SMS, הודעות VD RAW והודעות VD שבתוך זרם Codec 2 1600. בכל הודעה נבדקים ה-CRC, קידוד
ה-UTF-8 והכפילויות.

**העברה ל-Telegram.** ההעברה אופציונלית ופרטית. היא חלה רק על הודעות חיות (LIVE) מאותות קריאה שברשימת ההיתר, ורק
לצ'אט אחד שהגדרת. הודעות מדומות או מוקלטות לא מגיעות לצ'אט אמיתי.

**כלים נוספים:**
- משגרי Windows (‏.bat) בתוך החבילה.
- לשונית "SDR monitor (RX)" ב-Studio, עם ספקטרום, מפל (waterfall) והקלטה מוגבלת.
- תמיכה ב-VD בתוסף OnAir.
- ניתוח קמפיין TEST 001–100.
- מאגר IQ לבדיקות רגרסיה.
- מדידת ביצועים (bench).

## 2. ענף וקומיטים

| קומיט | תוכן |
|---|---|
| `d6ac56a` | אבן דרך A: מקלט, מפענח, גשר Telegram, אשף הגדרה, בודק, משגרי Windows, CI |
| `c38dafc` | ‏B1–B3/B6: לשונית Studio, בקרת LNA ואנטנה, מקליט SigMF |
| `3e0903b` | ‏B4/B5: VD ב-OnAir, בדיקות SoapySDR ו-Pluto |
| `fd36b15` | בדיקת ACL לפי SDDL; פער וכיוון מחדש באותו בלוק |
| `33da351` | ‏B7–B9: קמפיין, מאגר IQ, bench, שלבי CI ב-Windows |
| `df2d1e3` | תיקוני Windows CI (כינוי `LA`, שליחה חוסמת בתחליף), דו-כיווניות ב-Studio, מסמכים וצילומי מסך |
| `01b2c2c` | RSP1A ו-RSP1B כמקלטים חלופיים: זיהוי, בחירה, יכולות, ניתוק וחיבור מחדש |

הקומיט האחרון בענף מעדכן רק את הדוח הזה.

## 3. ארכיטקטורה

```
RSP1B → SDRconnect (ws://127.0.0.1:5454) ─┐
SoapySDR (sdrplay / plutosdr, RX בלבד) ───┤→ Source → Decoder (libm17link IqReceiver) → הרכבת הודעה
קובץ SigMF / אות מדומה ───────────────────┘        ↓ אירועים ומונים            ↓
                                           יומן הפעלה (events.jsonl, messages.csv)   גשר Telegram (מסנן מדיניות, תור חסום)
```

כל שלב נספר ונרשם ביומן: ‏RF_DETECTED, ‏M17_SYNC, ‏LSF_VALID, ‏PACKET_RECEIVED, ‏CRC_VALID, ‏MESSAGE_DECODED,
‏MESSAGE_ACCEPTED, ‏TELEGRAM_QUEUED, ‏TELEGRAM_API_ACCEPTED ו-TELEGRAM_FAILED. פירוט מלא נמצא ב-
[SDR_ARCHITECTURE.md](../phase12/SDR_ARCHITECTURE.md).

## 4. תמיכה ב-RSP1A וב-RSP1B

התמיכה עוברת דרך SDRconnect WebSocket API 1.0.3, והקצב המומלץ הוא 250000 S/s. שני הדגמים מטופלים אותו דבר, בלי
הנחה על דגם מסוים. המכשיר המחובר עכשיו הוא RSP1A.

**בחירת מקלט.**
- ברירת המחדל: המקלט הפעיל ב-SDRconnect.
- לפי שם: `device_name`, או `--device-name`.
- לפי מספר סידורי: `device_serial`. ה-API מדווח שמות בלבד, ולכן מספר סידורי שאי אפשר לאמת נדחה עם הסבר. אין
  הנחה שקטה.

**החלפה ונפילה.**
- החלפת מקלט באמצע ריצה נרשמת כ-DEVICE_CHANGED, והיכולות נקראות מחדש.
- ניתוק נרשם כ-DEVICE_LOST, ואחריו ניסיון חיבור כל 5 שניות ו-DEVICE_RECONNECTED.

**זיהוי.** שם המקלט האמיתי מוצג במסוף, ב-Studio, ביומן ובכל הודעת Telegram. אין צורך ב-SoapySDR.

**מה מוצג.** קצב IQ נמדד, פערים (gaps), הצפות ורמת הערוץ ב-dBFS לא מכוילת.

**בקרה.** ניתן לשנות את מצב ה-LNA ואת האנטנה רק לערכים ש-SDRconnect עצמו מדווח שהם חוקיים. ל-IF-AGC אין מאפיין
ב-API: ‏`agc_enable` הוא AGC של השמע, ולכן אינו בשימוש.

**תוויות.** ‏HOST_VERIFIED מול תחליף SDRconnect, ו-LIVE_SDR_UNVERIFIED.

## 5. תמיכה ב-Pluto

התמיכה ב-Pluto היא דרך SoapySDR (‏plutosdr), ‏**לקליטה בלבד**. בקוד אין קריאה לנתיב שידור.

נבדק מול מודול SoapySDR מדומה (6 בדיקות). מעולם לא רץ מול bindings אמיתיים או מול Pluto פיזי (LIVE_SDR_UNVERIFIED).

הוראות: [PLUTO_WINDOWS_SETUP.md](../phase12/PLUTO_WINDOWS_SETUP.md).

## 6. תאימות ל-OnAir

התוסף מציג עכשיו הודעות VD, גם מחבילות RAW וגם מזרם 1600. הוא משתמש באותו קוד VD של הקושחה (`m17l_vd.c`).

**כללי תצוגה:**
- הודעה שחוזרת מוצגת פעם אחת בלבד.
- טקסט SMS מוצג רק אם הוא UTF-8 תקין ומסתיים ב-NUL אחד.
- מתחת ל-LSF מוצפן מוצג "encrypted, not decoded".

**תוצאות.** בדיקת המחשב: 35 בדיקות, 0 כשלים (HOST_VERIFIED). התוסף נבנה ב-MinGW בלי אזהרות (CROSS_COMPILED).

פירוט: [ONAIR_COMPATIBILITY.md](../phase12/ONAIR_COMPATIBILITY.md).

## 7. חבילת Windows

ה-artifact בשם `windows-x64` כולל את התיקייה `sdr\`, את `requirements-sdr.txt`, את המסמכים ואת המשגרים:

| משגר | תפקיד |
|---|---|
| `INSTALL_SDR.bat` | יוצר סביבת `.venv-sdr` ומתקין את numpy |
| `TEST_OFFLINE.bat` | בדיקה ללא חומרה |
| `CHECK_SDR.bat` | בודק התקנה ותקינות |
| `SETUP_TELEGRAM.bat` | אשף הגדרת Telegram |
| `TEST_TELEGRAM.bat` | שולח הודעת בדיקה ל-Telegram |
| `START_SDRPLAY_RX.bat` | מפעיל קליטה מ-RSP1A או RSP1B (המקלט הפעיל); `START_RSP1B_RX.bat` זהה לו ונשאר לתאימות |
| `START_PLUTO_RX.bat` | מפעיל קליטה מה-Pluto |

המשגרים מחפשים Python בסדר הזה: `.venv-sdr`, ‏`py -3.12`, ‏`py -3`, ‏`python`. כל המשגרים הם CRLF.

## 8. הגדרת Telegram

1. יוצרים בוט משלך דרך ‎@BotFather‏.
2. מריצים `SETUP_TELEGRAM.bat`. הטוקן מוקלד מוסתר ונשמר ב-`%APPDATA%\M17Link\telegram_token.txt`, עם ACL שמתיר
   קריאה רק למשתמש שלך ול-SYSTEM. הבדיקה קוראת את ה-ACL כ-SDDL, כך שהיא לא תלויה בשפת Windows.
3. ההעברה דורשת רשימת היתר של אותות קריאה ו-chat id פרטי.

הטוקן אף פעם לא מועבר בשורת הפקודה, לא מודפס ולא נכתב ליומן. הסוכן לא יצר בוט ולא התחבר לחשבון Telegram שלך.

פירוט: [TELEGRAM_SETUP_WINDOWS.md](../phase12/TELEGRAM_SETUP_WINDOWS.md).

## 9. פורמטים נתמכים של הודעות M17

| פורמט | מבנה | מאיפה ב-DM32 |
|---|---|---|
| SMS | `05 | UTF-8 | 00 | CRC` | ‏Messages ← Write message (שידור כללי) ← ‏"Now, as data" |
| VD RAW | `00 D1 ...` | הודעה לתחנה בשם, עם בקשת אישור קבלה |
| VD בזרם Codec 2 1600 | בתים 8–15 של כל פריים, ההודעה בתור פעמיים | הודעה בזמן שיחה |

**הודעות שנדחות:** הודעות מוצפנות, UTF-8 שגוי, חבילות פגומות, ומפורמטים לא נתמכים.

## 10. כיסוי בדיקות בפועל

- **‏tests/sdr: ‏64 בדיקות** (`-W error`). אחת מהן רצה רק ב-Windows.
  - בחירת מקלט: RSP1A ו-RSP1B, לפי שם ולפי מספר סידורי, החלפה באמצע ריצה, ניתוק וחיבור מחדש, ויכולות לפי מקלט.
  - 10 הודעות השטח.
  - CRC שגוי, קטיעה, רעש, הצפנה.
  - בלוקים בגודל 1 ומעלה.
  - קצבים מ-62.5k עד 2M.
  - הסטת תדר (CFO) של ±1.5 ו-±3 קילוהרץ.
  - כפילויות, פערים, נפילה וכיוון מחדש של התדר.
  - רמת הערוץ.
  - פיצול מסגרות WebSocket.
  - מדיניות Telegram ומסירה, תצורה וסודות, ACL.
  - הבודק, המקליט, הקמפיין ומאגר ה-IQ.
- **SoapySDR:** 6 בדיקות.
- **Studio:** 3 בדיקות, כולל מעקב אחרי החלפת מקלט.
- **OnAir:** 35 בדיקות.
- **`offline-test --fast`:** ‏PASS, ‏11/11, כולל רצף האירועים המלא.
- **הבדיקות הקיימות (sdk ו-integration):** ‏443 עברו.

## 11. תוצאות פענוח ללא חיבור

- כל 9 המקרים במאגר ה-IQ עברו (`dataset check`), והפלט זהה בייט-לבייט בכל בנייה.
- מדידה חד-פעמית, לא בדיקה: אות חזק ונקי מפוענח בהסטת תדר של ±7.5 קילוהרץ, ולא בהסטה של ±8 קילוהרץ.
- הבדיקות עצמן אוכפות רק ±3 קילוהרץ.
- ב-bench פוענחו 22 מתוך 22 הודעות בכל קצב.

כל המספרים האלה הם על אות מדומה, **ואינם רגישות נמדדת של חומרה**. פירוט:
[DECODER_VALIDATION.md](../phase12/DECODER_VALIDATION.md).

## 12. תוצאות Windows CI

**ריצות שנכשלו, והתיקונים:**
- **‏d6ac56a:** ‏`TEST_OFFLINE.bat` עבר על Windows. השלב נכשל רק משום ש-`CHECK_SDR` מחזיר קוד יציאה 1 כשאין תצורה.
  תוקן.
- **‏c38dafc ו-fd36b15:** ‏2 מתוך 55 בדיקות נכשלו ב-Windows. שתיהן תוקנו בתחליף ובבדיקת ה-ACL, לא בהסתרה:
  - חשבון ה-runner הוא Administrator המובנה, ש-SDDL כותב אותו ככינוי `LA`.
  - התחליף שלח שינוי מאפיין על socket לא חוסם. ב-Windows חוצץ השליחה קטן יותר, ונזרק BlockingIOError.

**הריצה הנוכחית (‏df2d1e3, ריצה 49329018992):** ‏`windows-validation` עבר. נבדקו:
- ‏TEST_OFFLINE.bat
- ‏CHECK_SDR.bat
- ‏tests/sdr מול ה-DLL של החבילה
- ‏dataset: ‏9/9 PASS
- ‏bench

כל אלה WINDOWS_CI_VERIFIED.

**התמיכה ב-RSP1A וב-RSP1B (‏01b2c2c, ריצה 49333091833):** ‏`windows-validation` עבר. ‏tests/sdr על Windows: ‏63 עברו
ובדיקה 1 דולגה, כולל 9 בדיקות המקלטים החדשות.

## 13. מדידות ביצועים

| מערכת | קצב | מהירות ביחס לזמן אמת | ‏CPU (ליבה אחת) | בלוק p50 | בלוק p99 |
|---|---|---|---|---|---|
| ‏Linux, ‏4 ליבות, Python 3.13 | ‏250k | ‏39.5× | ‏2.5% | ‏1.25 ms | ‏1.52 ms |
| | ‏1M | ‏17.9× | ‏5.6% | ‏2.78 ms | ‏3.94 ms |
| | ‏2M | ‏8.7× | ‏11.6% | ‏5.54 ms | ‏9.47 ms |
| ‏Windows Server 2022 ‏(CI), Python 3.12.10 | ‏250k | ‏24.4× | ‏4.1% | ‏2.05 ms | ‏2.58 ms |
| | ‏1M | ‏9.8× | ‏10.2% | ‏5.10 ms | ‏5.80 ms |
| | ‏2M | ‏6.2× | ‏16.2% | ‏8.11 ms | ‏8.90 ms |

לקוח ה-WebSocket מעבד יותר מ-5.13 MS/s. פירוט: [PERFORMANCE_REPORT.md](../phase12/PERFORMANCE_REPORT.md).

## 14. מגבלות בחומרה חיה

- **‏LIVE_SDR_UNVERIFIED:** התחליף נכתב לפי מסמך ה-API, ו-SDRconnect אמיתי עשוי להתנהג אחרת.
- הרמות ב-dBFS לא מכוילות. אין dBm, אין RSSI ואין SNR.
- המקלט לא שולח אישור קבלה. הודעה שנשלחת עם "Ask for receipts" תשאיר את ה-DM32 בהמתנה.
- פער בזרם ה-IQ מבטל את השידור שהיה באמצע. המקלט לא מנחש על פני פער.

## 15. בעיות ידועות

רשימה מלאה: [KNOWN_ISSUES.md](../phase12/KNOWN_ISSUES.md). העיקריות:
- עברית עלולה להיראות הפוכה במסוף של Windows.
- כש-`control = true`, ההגדרות של SDRconnect לא משוחזרות ביציאה.
- תחליף SDRconnect נראה כמקור LIVE, אלא אם התווית נקבעת במפורש.
- ריצה אחת של חבילת הבדיקות הקיימת נכשלה פעם אחת בלי שנשמר שם הבדיקה, ושתי ריצות אחר כך עברו. הסיבה לא זוהתה.

## 16. צילומי מסך

ב-[docs/development/ui-previews/phase12/](../development/ui-previews/phase12/):
- `sdr_monitor_dark.png` ו-`sdr_monitor_light.png`: לשונית Studio על אות מדומה.
- `console_status_synthetic.png`: מסך המסוף. ‏PACKET_VALID, ‏7/7 הודעות, ו-TELEGRAM_READY מול בוט מדומה (MOCK).

## 17. הצעדים הבאים, בדיוק, לשחר

1. מורידים את ה-artifact ‏`windows-x64` של הריצה האחרונה בענף, ומחלצים אותו.
2. מריצים `INSTALL_SDR.bat`, אחר כך `TEST_OFFLINE.bat` (אמור לצאת PASS), ואחר כך `CHECK_SDR.bat`.
3. סוגרים SDRuno, ‏SDR#‏, HDSDR, ‏CubicSDR, ‏SDR++‎ ו-OnAir.
4. ב-SDRconnect: בוחרים את ה-RSP1A (או ה-RSP1B) ומפעילים WebSocket Server בפורט 5454. בחומת האש מאשרים רק רשת פרטית.
5. מריצים `SETUP_TELEGRAM.bat` עם בוט משלך, ואחר כך `TEST_TELEGRAM.bat`.
6. מריצים `START_SDRPLAY_RX.bat`, עם ה-RSP1A פעיל ב-SDRconnect. בודקים שהקצב הנמדד הוא כ-250000, שהפערים הם 0, ושהרמה עולה כשלוחצים PTT.
7. ב-DM32: ‏Messages ← Write message ← ‏"Now, as data". משדרים בהספק נמוך, במרחק סביר מה-SDR.
8. מריצים קמפיין: הודעות "TEST 001" עד "TEST 100", ורושמים אילו נשלחו. אחר כך:
   `python -m m17link_sdr campaign <session> --sent-list sent.txt`
9. שולחים בחזרה:
   - ‏`CHECK_SDR --json`.
   - תיקיית ההפעלה מ-`%APPDATA%\M17Link\sessions\`.
   - צילום מסך.
   - ספירה של כמה הודעות נשלחו וכמה התקבלו.

   בלי הטוקן.

מדריך מלא: [FIELD_TEST_TODAY_HE.md](../phase12/FIELD_TEST_TODAY_HE.md).

## 18. שאלות ל-ChatGPT

1. האם מסגור ה-IQ של SDRconnect (סוג של 2 בתים, ואחריו S16 I/Q שזורים, ממורכז על ה-LO) נכון לגרסה 1.0.3 ואילך?
2. האם לשחזר את הקצב ואת התדר של SDRconnect ביציאה כש-`control = true`?
3. האם חלון של 600 שניות לזיהוי כפילויות מתאים לקמפיין שבו חוזרים מספרי TEST?
4. האם טווח של ±7.5 קילוהרץ להסטת תדר ב-250 kS/s מספיק ל-RSP1B ול-DM32 בלי תיקון תדר?

פירוט: [CHATGPT_HANDOFF.md](../phase12/CHATGPT_HANDOFF.md).
