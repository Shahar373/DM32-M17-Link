# ערכת בדיקה מקדימה לא מקוונת ל-M17Link Preview 1 RC1 (Windows)

**פרטי. לא להפצה.** בערכה אין קושחה ואין בתים של ה-codec. הכלים רק קוראים קבצים. הם לא פותחים יציאה טורית, לא צורבים ולא משדרים. אין בערכה שום פקודה שמתקינה משהו.

## מה בודקים, ולמה בשני שלבים

| | קובץ | מה נבדק | כלי |
|---|---|---|---|
| שלב א | `M17Link-Preview-1-RC1-1579c0ed48ab.bin`, תמונת היישום בלבד (697,356 בתים) | ה-SHA-256 והגודל מול ראיית הבנייה הסופית. אחר כך ה-preflight המקורי, ללא שינוי (`--rxtx --release-only`), עם קובץ ה-map וקובץ ה-flags **של אותה בנייה** | `2_PREFLIGHT_APP_ONLY.bat` |
| מיזוג | יוצרים את הקובץ המשולב אצלך במחשב, מקובץ ה-NRF 049 **שלך** | כלי ה-codec של RadioFoundry בגרסה הנעוצה `56417e3e`. הקובץ נכתב מחוץ לתיקיית הערכה | `3_MERGE_CODEC_ON_PC.bat` |
| שלב ב | הקובץ המשולב (צפוי 996,868 בתים) | ההתחלה שלו היא בדיוק תמונת שלב א, אחריה ריפוד ‎0xFF עד ‎0xDC000, ואחריו חריץ ה-codec. אחר כך ה-preflight המלא: גיבויים, קובץ המקור, עמוד כיול יחיד ב-‎0x0B3000, וקוד וטבלאות של NRF-049 בחריץ | `4_PREFLIGHT_MERGED.bat` |
| אחרי התקנה (בעתיד) | קובץ קריאה חוזרת של זיכרון התוכנה, 1 MB | מנהל האתחול זהה לגיבוי, והזיכרון מ-‎0xC000 זהה לקובץ המשולב. **הכלי משווה קבצים בלבד ולא קורא מהמכשיר** | `5_CHECK_READBACK_FILE.bat` |

**ה-NO-GO הצפוי.** ה-preflight דורש את רשימת התכונות של הפרופילים המלאים. ה-Preview מבוסס על Lean ומשמיט בכוונה את שירותי הרשת, ולכן ה-preflight מדפיס תמיד `required features missing: DMR_IP_GATEWAY, NET_PPP, NET_HTTP, NET_WEBCTL, SNMP, TFTP, MDNS` ו-`RESULT: NO-GO`.
- הערכה מציגה את הפלט הזה כמו שהוא.
- היא מקבלת את הכשל הזה **רק** כש-`check_preview_preflight.py` מאשר שהרשימה זהה בדיוק לזו של דוח ה-Lean הנעוץ (`reference/pf-m17link-lean.json`). זה הכלל שה-CI מפעיל.
- **כל כשל אחר, או SKIP של בדיקה נדרשת, פירושו עצירה.**

## דרישות

- Windows 10 או 11.
- Python 3.8 ומעלה (`py -3 --version`). לא נדרשות חבילות נוספות, הכול מהספרייה הסטנדרטית.
- הקבצים שכבר אימתת:
  - `M17Link-Preview-1-RC1-1579c0ed48ab.bin`
  - `C:\dm32\stock\DM32_NRF_049_20251017.bin`
  - `C:\dm32\backup` (שתי קריאות של זיכרון התוכנה ושל הזיכרון החיצוני, `cal_page.bin` ו-`SHA256SUMS.txt`)
  - ערכת DM32-Trunking ב-`C:\dm32\DM32-Trunking`

**ה-RadioFoundry המקומי שלך (`a8941a69`) לא משמש כאן.** הוא נשאר כלי הכתיבה שמתועד ב-OPERATOR_VALIDATION. כלי המיזוג בערכה הוא מ-`56417e3e`, הגרסה הנעוצה של RC1.

## צעדים

1. פורסים את ה-ZIP אל `C:\M17Link\`. התוצאה: `C:\M17Link\M17Link-RC1-Offline-Preflight-Kit\`.
2. מעתיקים את `M17Link-Preview-1-RC1-1579c0ed48ab.bin` לתיקיית הערכה. אפשר גם להשאיר אותו ב-`C:\M17Link\RC1-1579c0ed48ab\` או ב-`firmware\` של חבילת ההערכה, כי הערכה מחפשת שם.
3. מריצים `1_VERIFY_KIT.bat`. התוצאה הנדרשת: `RESULT: KIT PASS`.
4. מריצים `2_PREFLIGHT_APP_ONLY.bat`. התוצאה הנדרשת: `RESULT: APP PASS`.
   - זו **לא** הרשאת התקנה.
   - בתמונה אחרת הכלי עוצר מיד עם `FAIL`.
5. מריצים `3_MERGE_CODEC_ON_PC.bat`. הכלי:
   - בודק את ה-SHA של קובץ המקור (`aff6b4dc…`).
   - כותב את `%USERPROFILE%\M17Link\private\M17Link-Preview-1-RC1-1579c0ed48ab_codec.bin`.
   - לא דורס קובץ קיים.
   - **אסור לשתף את הקובץ הזה**, כי הוא מכיל את ה-codec מקובץ המקור שלך.
6. מריצים בחלון cmd:

   ```bat
   4_PREFLIGHT_MERGED.bat --merged "%USERPROFILE%\M17Link\private\M17Link-Preview-1-RC1-1579c0ed48ab_codec.bin" --trunking-kit C:\dm32\DM32-Trunking
   ```

   התוצאה הנדרשת: `RESULT: GO`. שתי שורות ה-`codec` צריכות להיות PASS, וגם שורות ה-`backup`, ה-`stock` וה-`calibration`.
7. שומרים את התיקייה `work\` (דוחות JSON) יחד עם יומן הבדיקה.

ההתקנה עצמה היא החלטה שלך ונעשית בשלב HW2 של `m17link\docs\release\OPERATOR_VALIDATION.md`. הערכה לא כוללת אותה.

## אחרי התקנה (רק אם תחליט להתקין)

אחרי הקריאה החוזרת, שהיא פעולת קריאה בלבד שמתועדת בשלב 2.6, מריצים:

```bat
5_CHECK_READBACK_FILE.bat --merged "%USERPROFILE%\M17Link\private\M17Link-Preview-1-RC1-1579c0ed48ab_codec.bin" --readback C:\dm32\m17link\progmem_after.bin
```

התוצאה הנדרשת: `READBACK PASS`. אם מתקבל כשל, עוברים ל-`m17link\docs\phase27a\package\RECOVERY_HE.md`.

## כש-FAIL

| הודעה | משמעות | מה עושים |
|---|---|---|
| `KIT FAIL` | קובץ בערכה השתנה או חסר | לא משתמשים בערכה. פורסים מחדש מה-ZIP המקורי |
| `SHA-256 equals the final-build evidence` FAIL | זו לא תמונת ה-RC1 המאומתת | לא ממשיכים |
| `required features missing` עם רשימה אחרת מזו שלמעלה | הפרופיל שונה מהצפוי | עוצרים ומדווחים |
| `codec` FAIL | הקובץ המשולב לא נוצר מקובץ NRF 049 הנכון | לא משתמשים בקובץ |
| `backup`, `stock` או `calibration` FAIL או SKIP | חסר קובץ, או שקובץ שונה מהמתועד | מתקנים את הנתיב או עוצרים |

## מאיפה כל קובץ

`KIT_MANIFEST.json` מפרט לכל קובץ את ה-SHA-256 ואת המקור שלו:
- **קבצי M17Link:** מ-git בקומיט `1579c0e`.
- **RadioFoundry:** מ-git בקומיט `56417e3e`.
- **map ו-flags:** מאותה תיקיית בנייה שבה התמונה היא `9cccd8fc…`. ה-map מתאר תמונה באורך 697,356 בתים בדיוק (`__image_end`).
- **ייחוס Lean:** בנייה בקומיט `1579c0e`. ה-CI של אותו קומיט בנה תמונה זהה.
