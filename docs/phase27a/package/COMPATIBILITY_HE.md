<div dir="rtl">

# תאימות

| נושא | מצב | ראיה |
|---|---|---|
| דגם | Baofeng DM-32UV בלבד | SOURCE REVIEW (`docs/spec/hardware-dm32.md`) |
| קושחה מקורית | DM32.NRF.01.049, RF Revision A | רשום (`docs/hardware/dm32_identity.json`), לא אומת מחדש |
| קושחה מותקנת כעת | **לא ידוע** | צריך לבדוק ולרשום (A2) |
| זיכרון הבזק תוכנית | `C8 40 14`; התמונה נכנסת ל-0x0300C000..0x030E8000 | BUILD (סקריפט הקישור) |
| Bootloader 0x0000–0xBFFF | לא נכתב לעולם | SOURCE REVIEW |
| חריץ ה-codec 0x030E8000..0x03100000 | לא נכלל בתמונה; מגיע מקובץ ה-NRF 049 שלכם בהתקנה | SOURCE REVIEW |
| דף הכיול 0x0B3000 (זיכרון נתונים) | לא נכתב | SOURCE REVIEW |
| גביש 24 MHz → 168 MHz | כמו ב-RadioFoundry | SOURCE REVIEW |
| כבל | CH340 (יציאה ידועה אחרונה COM4 – לא להניח) | רשום |
| Windows | Windows 10/11 x64, Python 3.12 לכלי האבחון | CI (windows-2022) |

## מה לא תואם

- מכשירים אחרים, גרסות חומרה אחרות או קושחה מקורית אחרת: **לא נתמך**. לא להתקין.
- דרך ההתקנה של ה-bootloader של Baofeng (PTT + SK1) לא משמשת להתקנה: היא מוחקת את חריץ ה-codec.

</div>
