<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# מדריך אימות קושחה ב-Windows (שלב 16.1)

המדריך מסביר איך להפעיל את ערכת האימות `tools/firmware-validation/` במחשב Windows 11.
הערכה **קוראת בלבד**:

- היא לא צורבת קושחה, לא משדרת ולא משנה הגדרות, קודפלאג או כיול.
- היא לא כותבת לזיכרון ההבזק החיצוני ולא מאתחלת את המכשיר.
- היא פותחת יציאה טורית רק בפקודות שמקבלות `--port`, ושולחת בה רק בקשות קריאה מרשימה סגורה (`version`, `support`, `view --section m17_stack|tasks|m17link`).

> **חשוב:** צריבה של מכשיר ובדיקות עם מכשיר מחובר נעשות רק בידי בעל המכשיר, בנוכחותו, ולפי
> [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md). כל תוצאה בלי מכשיר מסומנת NOT VERIFIED או SIMULATION.

## 1. מה צריך

| רכיב | גרסה | הערה |
|---|---|---|
| Windows | 11 | גם Windows 10 עובד, אבל לא נבדק |
| Python | 3.12 (64 ביט) | מ-python.org. בהתקנה מסמנים "Add python.exe to PATH" |
| Git | כל גרסה עדכנית | להורדת המאגר |
| כבל תכנות | כבל ה-USB של המכשיר | רק לשלבים 6 ו-7 |

נתיב עם רווחים (למשל `C:\Users\My Name\DM32-M17-Link`) נתמך ונבדק בבדיקות.

## 2. התקנה (פעם אחת)

1. מורידים את המאגר:
   `git clone https://github.com/Shahar373/DM32-M17-Link.git`
2. פותחים את התיקייה `tools\firmware-validation`.
3. לוחצים פעמיים על **INSTALL.bat**.
   הקובץ יוצר סביבה וירטואלית `.venv` בתוך התיקייה `tools\firmware-validation` ומתקין בה רק את `pyserial` ו-`pytest`.
4. לוחצים פעמיים על **CHECK_ENVIRONMENT.bat**. כל השורות צריכות להיות PASS.
   אם מופיעה השורה `stack_expected.json missing`, הנתונים לא הופקו. הם מופקים ב-Linux עם `gen_data.py` ונשמרים במאגר.

## 3. הקבצים ומה כל אחד עושה

| קובץ | מה הוא עושה | נוגע במכשיר? |
|---|---|---|
| `INSTALL.bat` | יוצר `.venv` ומתקין תלויות | לא |
| `CHECK_ENVIRONMENT.bat` | בודק Python, pyserial וקבצי המאגר | לא |
| `RUN_HOST_TESTS.bat` | מריץ את בדיקות הערכה ואת בדיקות כלי הקושחה (pytest) | לא |
| `START_SIMULATOR.bat` | מריץ את כל זרימת הקריאה על תשובות סינתטיות (SYNTHETIC) | לא |
| `VERIFY_BUILD.bat` | מחשב SHA-256 ואורך של קובץ `.bin` ומשווה לרשומות הבנייה | לא |
| `LIST_PORTS.bat` | מציג את שמות היציאות הטוריות. לא פותח אף יציאה | לא |
| `READ_DIAGNOSTICS.bat` | מזהה את הקושחה המותקנת (`version`, `support`) | **כן, קריאה בלבד** |
| `READ_STACK_USAGE.bat` | קורא את מקטע `m17_stack` (או `tasks`) ושופט כל משימה | **כן, קריאה בלבד** |
| `GENERATE_REPORT.bat` | מפיק `report.json`, `report.md` ו-`report.html` מתיקיית תוצאות | לא |
| `OPEN_RESULTS.bat` | פותח את תיקיית התוצאות האחרונה | לא |

התוצאות נשמרות ב-`tools\firmware-validation\results\<זמן UTC>_<פקודה>\`. התיקייה לא נשמרת ב-Git.

## 4. סדר עבודה בלי מכשיר

1. `RUN_HOST_TESTS.bat`. מצופה: כל הבדיקות עוברות.
2. `START_SIMULATOR.bat`. מצופה: דוח עם התווית SYNTHETIC. כל משימה מקבלת PASS, WARN או FAIL לפי הספים בסעיף 7.
3. `VERIFY_BUILD.bat`, על קובץ `rfoundry_dm32.bin` שבנית בעצמך. מצופה: PASS אם ה-SHA-256 זהה לרשומת הבנייה של אותו commit.
   קושחה שנבנתה מ-commit אחר תיתן ערך אחר. זה תקין, כי זמן ה-commit נכנס לזהות הבנייה.
4. `GENERATE_REPORT.bat`, ואז פותחים את `report.html`.

## 5. בניית הקושחה (Linux או WSL בלבד)

אין לבנות את הקושחה ב-Windows עצמו, כי שרשרת הכלים csky-elf קיימת ל-Linux בלבד. ב-WSL (Ubuntu 24.04):

```bash
sudo apt-get install -y build-essential git python3 curl xz-utils
git clone https://github.com/Shahar373/DM32-M17-Link.git && cd DM32-M17-Link
sh firmware/scripts/fetch_toolchain.sh
sh firmware/scripts/fetch_radiofoundry.sh
sh firmware/scripts/build_profiles.sh m17link-lean
```

הקובץ נוצר ב-`firmware/_work/pr/build/m17link-m17link-lean/rfoundry_dm32.bin`. כדי להעתיק אותו ל-Windows:
`cp firmware/_work/pr/build/m17link-m17link-lean/rfoundry_dm32.bin /mnt/c/Users/<שם>/Desktop/`

**אסור להעלות את קובץ ה-`.bin` ל-Git או לפרסם אותו.**

## 6. זיהוי הקושחה במכשיר (בעל המכשיר בלבד)

לפני שמתחילים:

- המכשיר דולק, על ערוץ שאין בו שידור, והמשדר לא לחוץ.
- אין לחבר אנטנה לפלט של מגבר. אין צורך בשידור, והכלי לא משדר.
- מריצים קודם `LIST_PORTS.bat` ורושמים את היציאה (למשל `COM4`).

אחר כך מריצים `READ_DIAGNOSTICS.bat`, מזינים את היציאה ומשאירים את נתיב הלקוח ריק. מצופה: גרסת הקושחה, הפרופיל ו-SHA,
או BLOCKED אם הלקוח `rfoundry_debug.py` לא נמצא.

## 7. קריאת שימוש המחסנית (בעל המכשיר בלבד)

מריצים `READ_STACK_USAGE.bat`, מזינים את היציאה ואת הפרופיל, למשל `m17link-lean`. הכלי קורא את המקטע `m17_stack`.
אם המקטע לא נבנה בקושחה, הכלי קורא את `tasks` של RadioFoundry במקומו.

| מצב | משמעות |
|---|---|
| PASS | לפחות 128 בתים פנויים, ולפחות מה שהניתוח הסטטי מבטיח: הערך הסטטי ועוד מרווח של 128 בתים. למשל ל-idle לפחות 248 בתים |
| WARN | לפחות 128 בתים, אבל פחות ממה שהניתוח הסטטי מבטיח. כלומר הניתוח הסטטי פספס מסלול קריאות. **מדווחים** |
| FAIL | פחות מ-128 בתים פנויים, או ערך לא תקין. **מפסיקים את הבדיקה ומדווחים** |
| BLOCKED | אין יציאה, אין לקוח, או שהמקטע לא נבנה |
| NOT VERIFIED | נתון סטטי או סינתטי בלבד |

הערך הנמדד הוא "הכי מעט פנוי מאז ההדלקה" (high-water). הוא תקף רק אחרי שהמכשיר עבר את המצבים שבודקים:
קבלה, שליחה, תפריטים ומסך הודעות בעברית. מומלץ לקרוא פעם אחת מיד אחרי ההדלקה, ופעם נוספת אחרי מעבר על
[HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md).

הכלי מציג ליד כל משימה את המינימום שהניתוח הסטטי מבטיח (`stack_expected.json`): הערך הסטטי ועוד 128 בתים.
ערך נמדד נמוך מזה לא צפוי, כי הניתוח הסטטי הוא חסם עליון לעומק. אם זה קורה, הכלי מסמן WARN, ויש לדווח על כך.

## 8. בעיות נפוצות

| תסמין | פתרון |
|---|---|
| `python is not recognized` | מתקינים Python 3.12 עם "Add to PATH", או מריצים `INSTALL.bat` שמחפש גם את `py -3.12` |
| `No module named serial` | מריצים `INSTALL.bat` שוב |
| `port refused` | שם היציאה חייב להיות `COMn` (ב-Linux: `/dev/ttyUSBn` או `/dev/ttyACMn`) |
| הקובץ נסגר מיד | הקבצים עוצרים בסוף (`pause`). אם החלון נסגר בכל זאת, מריצים אותו מתוך `cmd` כדי לראות את השגיאה |
| SHA לא תואם | בודקים שהקובץ נבנה מאותו commit ומאותו פרופיל |

## 9. מה לשלוח אחרי בדיקה

את כל תיקיית התוצאות (`results\...`), כולל `report.html`, ואת הרשימה המסומנת מ-[HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md).
התיקייה לא מכילה סיסמאות או נתוני קודפלאג.

</div>
