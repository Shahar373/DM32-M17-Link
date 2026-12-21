<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# Field Preview 2: הכנה והתקנה מפוקחת

הקושחה ניסיונית, ועדיין לא נבדקה על מכשיר. הערכה מכינה ובודקת קבצים במחשב בלבד. אין בה כלי צריבה, והיא לא פותחת יציאה טורית.
הצריבה עצמה נעשית ידנית, בכלי של DM32-Trunking שכבר שימש במכשיר הזה, ורק באישור בעל המכשיר.

**המכשיר:** Baofeng DM-32UV, קושחת מקור DM32.NRF.01.049, טוען BFUV32-V2, כבל CH340 (בעבר ב-COM4), Windows x64 עם Python 3.12.

## הקבצים שרק לך יש

הערכה לא כוללת אותם, ואסור לשתף אותם.

| קובץ | מקום ברירת המחדל | לשם מה |
|---|---|---|
| `DM32_NRF_049_20251017.bin` | `C:\dm32\stock\` | מקור ה-codec |
| גיבוי: `read1`, `read2`, `cal_page.bin`, `SHA256SUMS.txt` | `C:\dm32\backup\` | בדיקה וחזרה לאחור |
| `app_from_dump.bin` | `C:\dm32\fw\` | קובץ החזרה למקור (R1) |
| `DM32-Trunking` | `C:\dm32\DM32-Trunking` | כלי ההתקנה והשחזור |
| RadioFoundry בגרסה `a8941a69` | `C:\dm32\RadioFoundry` | הגרסה שכבר כתבה למכשיר הזה |
| RadioFoundry בגרסה `56417e3e` | `C:\dm32\RadioFoundry-m17` | תרגול בסימולציה ואבחון |

## שני קבצים שונים, לא להחליף ביניהם

- `M17Link-FP2.bin` הוא **היישום בלבד**, בלי codec. לא צורבים אותו לבדו.
- `M17Link-FP2_codec.bin` הוא **התמונה הממוזגת**. היא נוצרת אצלך במחשב, ורק אותה צורבים. היא מכילה codec של היצרן ולכן נשארת פרטית.

שום אחד מהם אינו קובץ עדכון של Baofeng. **לא לטעון אותם במצב העדכון (PTT + SK1).**

## שלב א: במחשב, בלי מכשיר

לפרוק את הערכה לתיקייה חדשה ולפתוח בה PowerShell. כל קובץ `bat` מעביר את הפרמטרים שלו ל-`fp2_kit.py`.

| # | פקודה | התוצאה הנדרשת |
|---|---|---|
| 1 | `.\1_VERIFY_KIT.bat` | `KIT PASS` |
| 2 | `.\2_CHECK_APP.bat` | `APP PASS` |
| 3 | `.\3_MERGE_CODEC.bat --out C:\dm32\m17link\M17Link-FP2_codec.bin` | `MERGE WRITTEN` |
| 4 | `.\4_CHECK_MERGED.bat --merged C:\dm32\m17link\M17Link-FP2_codec.bin --trunking-kit C:\dm32\DM32-Trunking` | `GO for the next preparation step` |
| 5 | `.\5_CHECK_ROLLBACK.bat` | `ROLLBACK FILES PASS` |
| 6 | `.\6_REHEARSE.bat --merged C:\dm32\m17link\M17Link-FP2_codec.bin` | `REHEARSAL PASS` |
| 7 | `.\7_READY.bat --merged C:\dm32\m17link\M17Link-FP2_codec.bin --trunking-kit C:\dm32\DM32-Trunking --port COM4` | `OFFLINE GO`, ואחריו פקודת הצריבה |

אם הקבצים נמצאים במקום אחר, אפשר להוסיף `--stock`, `--backup`, `--restore` ו-`--upstream`.

**איך לקרוא את הפלט**

- `NOT SUPPORTED BY DESIGN`: יכולת שהושמטה בכוונה, למשל שירותי הרשת. זו לא תקלה.
- `GENUINE FAILURE`: תקלה אמיתית. עוצרים.
- בתוך פלט ה-preflight תופיע השורה `RESULT: NO-GO` גם כשהכול תקין, בגלל שירותי הרשת שהושמטו. קובעת **שורת ה-RESULT האחרונה**, של הערכה.
- שלב 6 הוא סימולציה. הוא בודק את סדר הכתיבה ואת החזרה לאחור, ולא את הכבל או את המכשיר.

**עצירה:** כל תוצאה אחרת מזו שבטבלה. לא לעקוף, לא לשנות קבצים בערכה ולא להשתמש ב-`--force`.

## שלב ב: על המכשיר (רק באישור בעל המכשיר)

כל השלבים כאן נעשים על חומרה בלבד, ואף אחד מהם לא נבדק עם FP2.

1. לטעון את הסוללה, לחבר עומס דמה ולוודא שאיש לא לוחץ על PTT. לבדוק את מספר ה-COM במנהל ההתקנים.
2. מומלץ: לשמור את המצב הנוכחי של המכשיר בקריאה בלבד. המכשיר כבוי, מריצים, ומדליקים כשהכלי מבקש:

```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --progmem C:\dm32\m17link\progmem_before_fp2.bin
```

3. לכבות בכפתור.
4. **הצריבה.** להעתיק את הפקודה ששלב 7 הדפיס, ולהדליק כשהכלי מבקש. היא נראית כך:

```bash
py C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\m17link\M17Link-FP2_codec.bin
```

| תוצאה | מה עושים |
|---|---|
| `Written and verified by CRC` | ממשיכים |
| קוד יציאה 2 | לא נכתב דבר. קוראים את הסיבה ועוצרים |
| קוד יציאה 3 | הכתיבה נקטעה. מכבים ומריצים שוב את **אותה** פקודה, פעם אחת |
| המכשיר לא עונה פעמיים ברצף | עוצרים ומחליפים כבל (FTDI FT232R) |

5. לכבות בכפתור.
6. לקרוא חזרה (קריאה בלבד):

```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --progmem C:\dm32\m17link\progmem_after_fp2.bin
```

7. לכבות, ולבדוק במחשב:

```bash
.\8_CHECK_READBACK.bat --merged C:\dm32\m17link\M17Link-FP2_codec.bin --readback C:\dm32\m17link\progmem_after_fp2.bin --trunking-kit C:\dm32\DM32-Trunking
```

   נדרש `READBACK PASS`. כל תוצאה אחרת: `ROLLBACK_HE.md`.
8. להמשיך ל-`ACCEPTANCE_HE.md`.

## מה נכתב ומה לא

| אזור | כתובות | נכתב? |
|---|---|---|
| bootloader | ‎0x000000–0x00BFFF | לא. הכלי מסרב |
| היישום | מ-0x00C000. הסוף מופיע ב-`BUILD_MANIFEST.json` | כן |
| ה-codec | מ-0x0E8000 | כן, מתוך קובץ המקור שלך |
| זיכרון הנתונים: ערוצים, וכיול ב-0x0B3000 | שבב נפרד | לא בהתקנה |

## אסור

`--force`, `--attach`, `--boot reset`, `--write-q128`, הקובץ הכללי `DM32.01.01.049.bin`, ו-`dm32_migrate.py flash`.

</div>
