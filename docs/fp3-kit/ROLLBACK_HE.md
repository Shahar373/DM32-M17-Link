<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# FP3 RC1: חזרה לאחור

**חשוב לדעת:** הדרכים R1, ‏R2 ו-R4 תורגלו על מכשיר מדומה בלבד. R1 מעולם לא הורצה על מכשיר אמיתי.

ה-boot ROM עונה לפני שהיישום עולה, ולכן גם קושחה פגומה לא אמורה לחסום את הכבל. ‏R1, ‏R2 ו-R4 לא כותבות ל-bootloader, לערוצים ולכיול.

## באיזו דרך לבחור

| מצב | מה עושים |
|---|---|
| `NOT WRITTEN` (קוד 2) | לא נכתב דבר, אין מה לשחזר |
| `WRITE INTERRUPTED` (קוד 3) | לכבות ולהריץ שוב את אותה פקודה, פעם אחת. נקטע שוב: R1 |
| `READBACK FAIL` | לא להדליק רגיל. R1 |
| `READBACK FAIL` עם המילה `BOOTLOADER` | **לעצור. לא לכתוב שום דבר**, ולשלוח את הפלט |
| `READBACK FAIL` כי הכבל מחובר למכשיר האחר | לחבר את הנכון ולקרוא שוב |
| המכשיר משדר בלי שביקשת | לנתק סוללה מיד. ‏R1, ולא מנסים שוב |
| המכשיר לא עולה או מאתחל שוב ושוב | R1. ב-A אפשר גם R2 |
| המכשיר עובד, אבל רוצים לחזור | A: ‏R2. ‏B: ‏R1. אחרי מעבר בין RX ל-TRX: ‏R4 |
| ה-boot ROM לא עונה פעמיים ברצף | לעצור ולהחליף כבל |

לכל מכשיר יש פרק משלו. **לא מעתיקים פקודה מהפרק של המכשיר השני.** לפני כל פקודה המכשיר כבוי. אחרי כל חזרה נדרש `RESTORE PASS`.

## מכשיר A (`C:\dm32`)

### A-R1: לקושחת המקור

```bash
py -u C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\fw\app_from_dump.bin
```

לכבות, לקרוא ולבדוק שכל זיכרון התוכנית זהה לגיבוי של A:

```bash
.\FP3.bat read --radio A --what restored --port COM4 --run
```
```bash
.\FP3.bat restored --radio A
```

### A-R2: ל-FP2

```bash
py -u C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\m17link\M17Link-FP2_codec.bin
```
```bash
.\FP3.bat read --radio A --what restored --port COM4 --run
```
```bash
.\FP3.bat restored --radio A --to previous
```

הקובץ הזה מכיל את ה-codec של A. **לא צורבים אותו ל-B.**

### A-R4: ל-FP3 שהייתה לפני כן

אחרי מעבר בין RX ל-TRX, או אחרי קושחה מתוקנת מאותו סוג. `XXXXXXX` הוא ה-commit של הקושחה שחוזרים אליה; השם המדויק נמצא בתיקייה `fp3`. כאן חזרה מ-TRX ל-RX:

```bash
py -u C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\fp3\M17Link-FP3-RX-XXXXXXX-MERGED-RADIO-A.bin
```
```bash
.\FP3.bat read --radio A --what restored --port COM4 --run
```
```bash
.\FP3.bat restored --radio A --to fp3 --file C:\dm32\fp3\M17Link-FP3-RX-XXXXXXX-MERGED-RADIO-A.bin
```

## מכשיר B (`C:\dm32-b`)

ל-B אין FP2, ולכן אין לו R2.

### B-R1: לקושחת המקור

```bash
py -u C:\dm32-b\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32-b\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32-b\fw\app_from_dump.bin
```

לכבות, לקרוא ולבדוק שכל זיכרון התוכנית זהה לגיבוי של B:

```bash
.\FP3.bat read --radio B --what restored --port COM4 --run
```
```bash
.\FP3.bat restored --radio B
```

### B-R4: ל-FP3 שהייתה לפני כן

```bash
py -u C:\dm32-b\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32-b\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32-b\fp3\M17Link-FP3-RX-XXXXXXX-MERGED-RADIO-B.bin
```
```bash
.\FP3.bat read --radio B --what restored --port COM4 --run
```
```bash
.\FP3.bat restored --radio B --to fp3 --file C:\dm32-b\fp3\M17Link-FP3-RX-XXXXXXX-MERGED-RADIO-B.bin
```

## מה לא חוזר

ערוצים והגדרות שנמחקו או שונו ב-FP3: אף כלי כאן לא כותב לזיכרון הנתונים. מחזירים אותם מהקובץ ששמרת ב-CPS.

אחרי חזרה מ-RX לכל קושחה אחרת, **המכשיר יכול שוב לשדר**. עומס דמה נשאר מחובר.

## R3: מוצא אחרון

רק כששום כבל לא מגיע ל-boot ROM: מצב העדכון של היצרן (PTT + SK1), עם קובץ היצרן **של אותה גרסה**. הוא מוחק את כל אזור היישום ולא קורא חזרה.

- מכשיר A: ‏`DM32_NRF_049_20251017.bin`.
- מכשיר B: רק קובץ שמתאים לגרסה ש-`identify` הציג. אם אין קובץ כזה, אין R3 ל-B. **לא משתמשים בקובץ של A כניסיון.**

הפרטים: `m17link/docs/hardware/RECOVERY.md` שבערכה.

## אסור

`--force`, ‏`--replace-stage`, ‏`--attach`, ‏`--boot`, ‏`--write-q128`, קובץ שחזור של המכשיר האחר, והדלקות חוזרות באמצע כתיבה שנכשלה.

</div>
