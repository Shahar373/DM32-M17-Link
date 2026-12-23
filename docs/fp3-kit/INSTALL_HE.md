<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# FP3 RC1: התקנה

שני מכשירים, אחד בכל פעם. לכל מכשיר: **פקודה לפני הצריבה, צריבה ידנית, פקודה אחרי.**
הערכה לא צורבת ולא משדרת. אם משהו נכשל, עוצרים ושולחים את הפלט. לא מתקנים קבצים ידנית.

| | מכשיר A | מכשיר B |
|---|---|---|
| איזה | הקיים, עם FP2 | החדש, עם קושחת המפעל |
| קושחת מקור | `DM32.NRF.01.049` | `DM32.NRF.01.049` |
| שבב נתונים | `852018` | `ef4018` |
| דף כיול | `0x0B3000` | `0x0A7000` |
| תיקייה | `C:\dm32` | `C:\dm32-b` |

## לבנות את הערכה (פעם אחת)

צריך WSL עם Ubuntu 24.04 (אם אין: `wsl --install -d Ubuntu-24.04`, והפעלה מחדש). ב-PowerShell:

```powershell
wsl -d Ubuntu-24.04 --cd "$HOME\Downloads" -- bash -c "curl -fsSL https://raw.githubusercontent.com/Shahar373/DM32-M17-Link/release/fp3-rc1-preparation/tools/fp3-kit/owner_build.sh | sh"
```

בסוף מופיע `DONE` והתיקייה של הערכה, בתוך Downloads. את שאר הפקודות מריצים ב-PowerShell **בתיקייה הזו**.

| בשם התיקייה | המשמעות |
|---|---|
| `M17Link-FP3-TRX-UNVERIFIED-Kit` | לבדיקה בלבד. אין בה פקודת צריבה |
| `M17Link-FP3-TRX-Kit` | אושרה על ידיך. אפשר להתקין |

האישור הוא שלך בלבד: בודקים את הערכה, ואומרים במפורש שאתה מאשר את ה-SHA-256 שלה. אחרי שהאישור נרשם, בונים שוב באותה פקודה.

## הכנה (פעם אחת)

צריך Windows עם PowerShell 5.1 ו-Python 3.12. אם עוד לא העתקת מ-A ל-B את הכלים ואת קובץ היצרן:

```powershell
'RadioFoundry','RadioFoundry-m17','DM32-Trunking','stock' | % { robocopy "C:\dm32\$_" "C:\dm32-b\$_" /E /NFL /NDL /NJH }
```

```powershell
.\FP3.bat verify
```
```powershell
.\FP3.bat prereq --radio A
```
```powershell
.\FP3.bat prereq --radio B
```
```powershell
.\FP3.bat storage --radio A
```
```powershell
.\FP3.bat storage --radio B
```

`storage` אומר מתוך הגיבוי אם ההגדרות יישמרו. אם כתוב `a storage claim WOULD BE REQUIRED`: ‏TX inhibit כבוי **בכל הדלקה**, ושום הגדרה או ערוץ לא נשמרים. ההסבר המלא: [BACKUP_RADIO_B_HE.md](BACKUP_RADIO_B_HE.md#מה-הקושחה-תמצא-בזיכרון-הנתונים).

נדרש `KIT PASS` ופעמיים `PREREQUISITES PASS`. **הגיבוי של B שכבר עשית תקף. לא קוראים אותו שוב.** ודא שיש ממנו עותק בדיסק אחר:

```powershell
.\FP3.bat backup --radio B --copy E:\radio-b-backup
```

## מכשיר B (ראשון)

סוללה מלאה, **עומס דמה מחובר**, אף אחד לא נוגע ב-PTT. מספר ה-COM לפי מנהל ההתקנים (כאן `COM4`).

**1. לפני הצריבה.** המכשיר כבוי. מקלידים `READ B`, ומדליקים כשהכלי מבקש. הקריאה ארוכה:

```powershell
.\FP3.bat before --radio B --port COM4
```

הפקודה בודקת לפי הסדר: זהות וגיבוי, כלים, קובץ ממוזג עם ה-codec של המכשיר הזה, בדיקה לא מקוונת כולל התקנה וחזרה מדומות, קריאת המכשיר, והתאמה בינו לבין הגיבוי. נדרש `ALL STEPS PASSED`.

**2. הצריבה.** עצירה: אתה מאשר כל מכשיר בנפרד, ורושם זאת בגיליון "מכשירים ואישורים". פתח את `ROLLBACK_HE.md`.
מכבים את המכשיר, מעתיקים את פקודת ה-`py` ש-`before` הדפיס, **בלי לשנות אותה**, ומריצים. כתוב לידה `It CAN TRANSMIT`: הקושחה יכולה לשדר. אם לא הודפסה פקודה, לא צורבים.

**3. אחרי הצריבה, לפני הדלקה רגילה.** מכבים, מריצים, מקלידים `READ B`, ומדליקים כשהכלי מבקש:

```powershell
.\FP3.bat after --radio B --port COM4
```

נדרש `ALL STEPS PASSED`. נבדקים כל זיכרון התוכנית וכל זיכרון הנתונים. אחרת: `ROLLBACK_HE.md`.

**4. הדלקה ראשונה.** ב-`diag` צריך להופיע `cal factory`, ‏`rf A`, ובשבב `EF4018` (ב-A: ‏`852018`). אחרת מכבים ועוצרים.

## מכשיר A (רק אחרי ש-B עבר את בדיקות הקליטה)

קודם שומרים את הערוצים בתוכנת התכנות. אחר כך אותם ארבעה שלבים:

```powershell
.\FP3.bat before --radio A --port COM4
```
```powershell
.\FP3.bat after --radio A --port COM4
```

ב-`before` צריכה להופיע השורה `the radio holds FP2`: היא מוכיחה שהדרך חזרה ל-FP2 מוכנה.

## רשימת בדיקות על המכשיר

הפירוט וסימון התוצאות ב-`ACCEPTANCE_WORKBOOK_EXTENDED_HE.xlsx`. לפי הסדר, ולא מדלגים:

- ☐ בחיבור הראשון, על עומס דמה, נורת השידור לא נדלקת.
- ☐ `diag`: כיול, ‏`rf A` ושבב נכונים.
- ☐ מדידת זיכרון המודם (ST-02, שלב 1.5 ב-`docs/fp3/TWO_RADIO_PLAN.md`) לפני שינוי כל הגדרה. **דורשת אישור נפרד.**
- ☐ אחרי הפעלה: TX מהמחשב כבוי, אישורי קבלה כבויים, אין שידור.
- ☐ קליטה בלבד, `TX inhibit` דולק: M17, ‏HD LIVE, ‏HD DATA.
- ☐ שידור M17 מהמקשים, על עומס דמה. **אישור נפרד.**
- ☐ Gateway: תחילה Disarm, ‏TX inhibit, ניתוק כבל וסגירת התוכנה (GW-13), ורק אז הודעות.
- ☐ HD מהמקשים, ואחרון HD מה-Gateway. **לפני כל שידור HD נדרשת החלטתך על רישוי IMBE ועל הפליטה.**

## טוב לדעת

- `.\FP3.bat classify --file "נתיב"` אומר מה קובץ מסוים, בלי לשנות אותו.
- קובץ `APP-ONLY` לא צורבים. קובץ `MERGED-RADIO-A` שייך ל-A בלבד, ו-`MERGED-RADIO-B` ל-B בלבד.
- ה-Gateway נבדק מול הקושחה: `.\FP3.bat gateway --file C:\gateway\RELEASE`. רק `GATEWAY PASS` מתיר להפעיל את ה-TX שלו.

## אסור

`--force`, ‏`--replace-stage`, ‏`--attach`, ‏`--boot`, ‏`--write-q128`, קובץ של המכשיר האחר, מצב העדכון של היצרן (PTT + SK1) עם קובץ מכאן, או עריכת קובץ בערכה כדי לקבל `PASS`.

</div>
