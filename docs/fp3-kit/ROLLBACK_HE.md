<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# FP3 RC1: חזרה לאחור

**חשוב לדעת:** הדרכים R1 ו-R2 תורגלו על מכשיר מדומה בלבד. R1 מעולם לא הורצה על מכשיר אמיתי.

ה-boot ROM עונה לפני שהיישום עולה, ולכן גם קושחה פגומה לא אמורה לחסום את הכבל. ‏R1 ו-R2 לא כותבות ל-bootloader, לערוצים ולכיול.

## באיזו דרך לבחור

| מצב | מה עושים |
|---|---|
| `NOT WRITTEN` (קוד 2) | לא נכתב דבר, אין מה לשחזר |
| `WRITE INTERRUPTED` (קוד 3) | לכבות ולהריץ שוב את אותה פקודה, פעם אחת. נקטע שוב: R1 |
| `READBACK FAIL` | לא להדליק רגיל. R1 |
| `READBACK FAIL` עם המילה `BOOTLOADER` | **לעצור. לא לכתוב שום דבר**, ולשלוח את הפלט |
| `READBACK FAIL` כי הכבל מחובר למכשיר האחר | לחבר את הנכון ולקרוא שוב |
| המכשיר לא עולה או מאתחל שוב ושוב | R1. ב-A אפשר גם R2 |
| המכשיר עובד, אבל רוצים לחזור | A: ‏R2. ‏B: ‏R1 |
| ה-boot ROM לא עונה פעמיים ברצף | לעצור ולהחליף כבל |

## R1: חזרה לקושחת המקור

**לכל מכשיר הקובץ שלו.** `app_from_dump.bin` נחתך מהגיבוי של אותו מכשיר. המכשיר כבוי לפני הפקודה.

מכשיר A:

```bash
py C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\fw\app_from_dump.bin
```

מכשיר B:

```bash
py C:\dm32-b\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32-b\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32-b\fw\app_from_dump.bin
```

לכבות, לקרוא ולבדוק (כאן B):

```bash
.\FP3.bat read --radio B --what restored --port COM4 --run
```
```bash
.\FP3.bat restored --radio B
```

נדרש `RESTORE PASS`: כל זיכרון התוכנית זהה לגיבוי, ודף הכיול לא השתנה.

## R2: חזרה ל-FP2, מכשיר A בלבד

```bash
py C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\m17link\M17Link-FP2_codec.bin
```
```bash
.\FP3.bat read --radio A --what restored --port COM4 --run
```
```bash
.\FP3.bat restored --radio A --to previous
```

נדרש `RESTORE PASS`. ערוצים שנמחקו או שונו ב-FP3 **לא** חוזרים: אף כלי כאן לא כותב לזיכרון הנתונים. מחזירים אותם מהקובץ ששמרת ב-CPS.

הקובץ של FP2 מכיל את ה-codec של A. **לא צורבים אותו ל-B.**

## R3: מוצא אחרון

רק כששום כבל לא מגיע ל-boot ROM: מצב העדכון של היצרן (PTT + SK1), עם קובץ היצרן **של אותה גרסה**. הוא מוחק את כל אזור היישום ולא קורא חזרה.

- מכשיר A: ‏`DM32_NRF_049_20251017.bin`.
- מכשיר B: רק קובץ שמתאים לגרסה ש-`identify` הציג. אם אין קובץ כזה, אין R3 ל-B. **לא משתמשים בקובץ של A כניסיון.**

הפרטים: `m17link/docs/hardware/RECOVERY.md` שבערכה.

## אסור

`--force`, ‏`--replace-stage`, ‏`--attach`, ‏`--boot`, ‏`--write-q128`, קובץ שחזור של המכשיר האחר, והדלקות חוזרות באמצע כתיבה שנכשלה.

</div>
