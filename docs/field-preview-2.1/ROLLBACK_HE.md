<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# FP2.1: חזרה לאחור

**חשוב לדעת:** כל הדרכים כאן תורגלו על מכשיר מדומה בלבד. R1 מעולם לא הורצה על מכשיר אמיתי.

ה-boot ROM עונה לפני שהיישום עולה, ולכן גם קושחה פגומה לא אמורה לחסום את הכבל. ה-bootloader, הערוצים והכיול לא נכתבים ב-R1 וב-R2.

## באיזו דרך לבחור

| מצב | דרך |
|---|---|
| `NOT WRITTEN` (קוד 2) | לא נכתב דבר, אין מה לשחזר |
| `WRITE INTERRUPTED` (קוד 3) | לכבות ולהריץ שוב את אותה פקודה, פעם אחת. נקטע שוב: R1 |
| הקריאה חזרה לא תואמת | R1. אם ההבדל ב-bootloader (מתחת ל-0x00C000): לעצור, ולא לכתוב שוב |
| המכשיר לא עולה או מאתחל שוב ושוב | R1. במכשיר A אפשר גם R2 |
| המכשיר עובד, אבל רוצים לחזור | A: ‏R2, חזרה ל-FP2. B: ‏R1 |
| ה-boot ROM לא עונה פעמיים ברצף | לעצור ולהחליף כבל |

## R1: חזרה לקושחת המקור

המכשיר כבוי לפני כל פקודה. **לכל מכשיר התיקייה שלו.** למכשיר A:

```bash
powershell -ExecutionPolicy Bypass -File C:\dm32\DM32-Trunking\hardware\install-kit\Restore-Dm32Stock.ps1 -Port COM4 -Root C:\dm32
```

למכשיר B:

```bash
powershell -ExecutionPolicy Bypass -File C:\dm32\DM32-Trunking\hardware\install-kit\Restore-Dm32Stock.ps1 -Port COM4 -Root C:\dm32-b
```

בלי `-Root` הסקריפט לוקח את הקבצים של A. הוא מבקש להקליד `RESTORE`.

לכבות, לקרוא, ולבדוק (כאן B):

```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --progmem C:\dm32\m17link\restored_b.bin
```
```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --q128 C:\dm32\m17link\cal_restored_b.bin --q128-range 0xB3000:0xB4000
```
```bash
.\9_CHECK_RESTORED.bat --radio B --readback C:\dm32\m17link\restored_b.bin --cal C:\dm32\m17link\cal_restored_b.bin
```

נדרש `RESTORE PASS`: כל זיכרון התוכנית זהה לגיבוי, ודף הכיול לא השתנה.

## R2: חזרה ל-FP2 (מכשיר A)

צורבים את אותו קובץ ממוזג של FP2 שהיה במכשיר. שלב 7A כבר בדק שהוא זהה למה שנקרא ממנו:

```bash
py C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app "C:\dm32\m17link\M17Link-FP2_codec.bin"
```

קוראים חזרה כמו ב-R1, לקבצים `restored_a.bin` ו-`cal_restored_a.bin`, ובודקים:

```bash
.\9_CHECK_RESTORED.bat --radio A --to previous --readback C:\dm32\m17link\restored_a.bin --cal C:\dm32\m17link\cal_restored_a.bin
```

נדרש `RESTORE PASS`. ‏FP2 מתעלמת מההגדרות ש-FP2.1 שמרה, אבל **ערוצים שנמחקו או שונו ב-FP2.1 לא חוזרים**: אף כלי כאן לא כותב לזיכרון הנתונים.

אפשר להשתמש ב-R2 גם במכשיר B, אבל הערכה מתרגלת אותו רק ל-A.

## R3: מוצא אחרון

רק כששום כבל לא מגיע ל-boot ROM: מצב העדכון של היצרן (PTT + SK1) עם `DM32_NRF_049_20251017.bin`. הוא מוחק את כל אזור היישום ולא קורא חזרה.
הפרטים: `m17link/docs/hardware/RECOVERY.md` שבערכה.

## אסור

`--force`, ‏`--replace-stage`, ‏`--attach`, ‏`--boot`, ‏`--write-q128`, קובץ שחזור של המכשיר האחר, והדלקות חוזרות באמצע כתיבה שנכשלה.

</div>
