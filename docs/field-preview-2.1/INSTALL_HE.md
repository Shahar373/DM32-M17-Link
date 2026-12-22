<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# FP2.1: הכנה והתקנה מפוקחת

הקושחה **עדיין לא רצה על אף מכשיר**. הערכה בודקת קבצים במחשב בלבד: אין בה כלי צריבה, והיא לא פותחת יציאה טורית.
את הצריבה עושים ידנית, בכלי של DM32-Trunking שכבר צרב את מכשיר A, ורק באישור הבעלים.

## שני מכשירים, שתי תיקיות

| | מכשיר A | מכשיר B |
|---|---|---|
| איזה מכשיר | המכשיר הנייד, מותקנת בו FP2 | ה-DM-32UV השני |
| התיקייה שלו | `C:\dm32` | `C:\dm32-b` |
| הגיבוי שלו | `C:\dm32\backup` | `C:\dm32-b\backup` |
| קובץ החזרה למקור | `C:\dm32\fw\app_from_dump.bin` | `C:\dm32-b\fw\app_from_dump.bin` |
| לאן אפשר לחזור | FP2 או קושחת המקור | קושחת המקור |

**מתחילים במכשיר B.** מכשיר A נשאר על FP2 עד ש-B עובר את חלקים א ו-ב ב-`ACCEPTANCE_HE.md`.

כמעט כל פקודה דורשת `--radio A` או `--radio B`. הערכה מזהה כל מכשיר לפי דף הכיול שלו, ועוצרת אם הגיבוי שייך למכשיר האחר.
על כל מכשיר מדביקים מדבקה עם האות שלו.

## מה צריך להיות במחשב

הקבצים האלה פרטיים. הם לא בערכה, ואסור לשתף אותם.

| קובץ | מקום |
|---|---|
| קושחת המקור `DM32_NRF_049_20251017.bin` | `C:\dm32\stock` |
| DM32-Trunking, גרסה `1d2c4734` | `C:\dm32\DM32-Trunking` |
| RadioFoundry, גרסה `a8941a69` (לצריבה) | `C:\dm32\RadioFoundry` |
| RadioFoundry, גרסה `56417e3e` (לתרגול ולאבחון) | `C:\dm32\RadioFoundry-m17` |
| `M17Link-FP2_codec.bin`, הקובץ שנצרב למכשיר A | `C:\dm32\m17link` |

את ערכת FP2 ואת `M17Link-FP2_codec.bin` **לא מוחקים ולא משנים**: הן הדרך חזרה ל-FP2.

יש שני קבצים שלא מחליפים ביניהם: `M17Link-FP2.1.bin` הוא היישום בלבד, בלי codec, ולא צורבים אותו.
`M17Link-FP2.1_codec.bin` נוצר אצלך בשלב 3, ורק אותו צורבים. אף אחד מהם לא נטען במצב העדכון של היצרן (PTT + SK1).

## שלב א: גיבוי של מכשיר B (פעם אחת, קריאה בלבד)

עושים את זה לפני כל צריבה, כשבמכשיר עדיין קושחת המקור. אם כבר הותקנה בו קושחה אחרת, עוצרים.
לבדוק במנהל ההתקנים מה מספר ה-COM, לוודא שאיש לא לוחץ על PTT, ולחבר עומס דמה. לפני כל פקודה המכשיר כבוי; מדליקים כשהכלי מבקש.

```bash
mkdir C:\dm32-b\backup\read1, C:\dm32-b\backup\read2, C:\dm32-b\fw
```
```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --progmem C:\dm32-b\backup\read1\progmem.bin --q128 C:\dm32-b\backup\read1\q128.bin
```

לכבות, להדליק, ולקרוא שוב. זו קריאה שנייה מהמכשיר, לא העתקה של הראשונה:

```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --progmem C:\dm32-b\backup\read2\progmem.bin --q128 C:\dm32-b\backup\read2\q128.bin
```

לקרוא בנפרד את דף הכיול ולרשום את הגיבובים:

```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --q128 C:\dm32-b\backup\cal_page.bin --q128-range 0xB3000:0xB4000
```
```bash
$b='C:\dm32-b\backup'; 'read1/progmem.bin','read1/q128.bin','read2/progmem.bin','read2/q128.bin','cal_page.bin' | % { (Get-FileHash "$b\$_").Hash.ToLower() + '  ' + $_ } | Set-Content -Encoding ascii "$b\SHA256SUMS.txt"
```

להעתיק את `C:\dm32-b\backup` לעוד מקום שאינו המחשב הזה.

## שלב ב: במחשב, בלי מכשיר

לפרוק את הערכה לתיקייה חדשה, לא על ערכת FP2, ולפתוח בה PowerShell.

| # | פקודה | התוצאה הנדרשת |
|---|---|---|
| 1 | `.\1_VERIFY_KIT.bat` | `KIT PASS` |
| 2 | `.\2_CHECK_APP.bat` | `APP PASS` |
| 3 | `.\3_MERGE_CODEC.bat --out C:\dm32\m17link\M17Link-FP2.1_codec.bin` | `MERGE WRITTEN` |

**רק למכשיר B, פעם אחת:** להכין את קובץ החזרה למקור. הכלי של DM32-Trunking מתרגל את הצריבה ואת החזרה על מכשיר מדומה, וכותב את הקבצים רק אם הכול עבר:

```bash
$m='C:\dm32\m17link\M17Link-FP2.1_codec.bin'
py C:\dm32\DM32-Trunking\tools\dm32-install-prep.py --upstream C:\dm32\RadioFoundry --progmem C:\dm32-b\backup\read1\progmem.bin --q128 C:\dm32-b\backup\read1\q128.bin --stock C:\dm32\stock\DM32_NRF_049_20251017.bin --image $m --image-sha256 (Get-FileHash $m).Hash.ToLower() --out C:\dm32-b\fw
```

נדרש `RESULT: all checks passed`. לקרוא גם את השורה `first boot`: אם כתוב בה `foreign`, ההגדרות של B אולי לא יישמרו בכיבוי. לרשום ולהמשיך.

סקריפט השחזור מחפש את הכלים בתוך התיקייה של B, אז יוצרים שם קיצורים אליהם:

```bash
cmd /c mklink /J C:\dm32-b\DM32-Trunking C:\dm32\DM32-Trunking
cmd /c mklink /J C:\dm32-b\RadioFoundry C:\dm32\RadioFoundry
```

ואז, לכל מכשיר בנפרד (כאן B):

| # | פקודה | התוצאה הנדרשת |
|---|---|---|
| 4 | `.\4_CHECK_MERGED.bat --radio B --merged C:\dm32\m17link\M17Link-FP2.1_codec.bin --trunking-kit C:\dm32\DM32-Trunking` | `GO for the next preparation step` |
| 5 | `.\5_CHECK_ROLLBACK.bat --radio B` | `ROLLBACK FILES PASS` |
| 6 | `.\6_REHEARSE.bat --radio B --merged C:\dm32\m17link\M17Link-FP2.1_codec.bin` | `REHEARSAL PASS` |
| 7 | `.\7_READY.bat --radio B --merged C:\dm32\m17link\M17Link-FP2.1_codec.bin --trunking-kit C:\dm32\DM32-Trunking` | `OFFLINE GO` |

**קובעת שורת ה-RESULT האחרונה.** בפלט של ה-preflight מופיעה שורה `NO-GO` גם כשהכול תקין, בגלל שירותי הרשת שהושמטו בכוונה. `GENUINE FAILURE` היא תקלה אמיתית.

כל תוצאה אחרת מזו שבטבלה: עוצרים. לא משנים קבצים בערכה ולא עוקפים בדיקה.

## שלב ג: איזה מכשיר על הכבל (קריאה בלבד)

הסוללה טעונה, עומס דמה מחובר, המכשיר כבוי לפני כל פקודה. למכשיר A מחליפים את `b` שבשמות הקבצים ב-`a`:

```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --progmem C:\dm32\m17link\before_b.bin
```
```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --q128 C:\dm32\m17link\cal_before_b.bin --q128-range 0xB3000:0xB4000
```

לכבות, ולבדוק:

```bash
.\7A_CHECK_CONNECTED.bat --radio B --merged C:\dm32\m17link\M17Link-FP2.1_codec.bin --progmem C:\dm32\m17link\before_b.bin --cal C:\dm32\m17link\cal_before_b.bin --trunking-kit C:\dm32\DM32-Trunking --port COM4
```

נדרש `CONNECTED GO`. הבדיקה מוודאת שזה המכשיר הנכון ושמה שיש בו מוכר, ומתרגלת את הצריבה והחזרה על התוכן שנקרא ממנו עכשיו.
**רק היא מדפיסה את פקודת הצריבה.**

## שלב ד: הצריבה (רק באישור הבעלים)

כאן נכתב למכשיר בפעם הראשונה. לפני כן עונים "כן" על הכול:

- `CONNECTED GO` התקבל היום, למכשיר שעל הכבל, ומאז לא הוחלף מכשיר.
- הסוללה טעונה, הכבל לא זז, ויש לפחות חצי שעה פנויה.
- `ROLLBACK_HE.md` פתוח מול העיניים.

1. להעתיק את הפקודה ש-7A הדפיסה, להריץ, ולהדליק כשהכלי מבקש. היא נראית כך:

```bash
py C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app "C:\dm32\m17link\M17Link-FP2.1_codec.bin"
```

| סיום | מה עושים |
|---|---|
| `RESULT: OK` | ממשיכים |
| `NOT WRITTEN` (קוד 2) | לא נכתב דבר. קוראים את הסיבה ועוצרים |
| `WRITE INTERRUPTED` (קוד 3) | לכבות ולהריץ שוב את **אותה** פקודה, פעם אחת. נקטע שוב: R1 ב-`ROLLBACK_HE.md` |
| המכשיר לא עונה פעמיים ברצף | לעצור ולהחליף כבל (FTDI FT232R) |

2. לכבות. לקרוא חזרה לשני קבצים **חדשים**, לפני ההדלקה הרגילה הראשונה:

```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --progmem C:\dm32\m17link\after_b.bin
```
```bash
py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --q128 C:\dm32\m17link\cal_after_b.bin --q128-range 0xB3000:0xB4000
```

3. לכבות, ולבדוק:

```bash
.\8_CHECK_READBACK.bat --radio B --merged C:\dm32\m17link\M17Link-FP2.1_codec.bin --readback C:\dm32\m17link\after_b.bin --cal C:\dm32\m17link\cal_after_b.bin --trunking-kit C:\dm32\DM32-Trunking
```

   נדרש `READBACK PASS`. כל תוצאה אחרת: לא מדליקים רגיל, ועוברים ל-`ROLLBACK_HE.md`.
4. להמשיך ל-`ACCEPTANCE_HE.md`.

## מה נכתב

| אזור | נכתב בצריבה? |
|---|---|
| bootloader, ‏0x000000 עד 0x00BFFF | לא. הכלי מסרב |
| היישום וה-codec, מ-0x00C000 | כן |
| זיכרון הנתונים: ערוצים, הגדרות וכיול | לא |

אחרי ההתקנה FP2.1 עצמה כותבת הגדרות וערוצים לזיכרון הנתונים, בזמן שמשתמשים בה. היא לא כותבת לדף הכיול.

## אסור

`--force`, ‏`--replace-stage`, ‏`--attach`, ‏`--boot`, ‏`--write-q128`, הקובץ הכללי `DM32.01.01.049.bin`, ושימוש בגיבוי של מכשיר אחד למכשיר האחר.

</div>
