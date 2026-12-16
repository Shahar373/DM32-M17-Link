<div dir="rtl">

# בניית קושחת M17Link Preview 1 RC1 במחשב Windows שלכם (WSL2)

המסמך הזה מסביר איך לבנות במחשב שלכם בדיוק את קובץ הקושחה הסופי של RC1, ולוודא שהוא זהה לקובץ שנבנה ונבדק בשלב 27A.
הבנייה **לא צורבת**, לא פותחת פורט טורי, לא מתחברת לרדיו ולא משדרת. ההתקנה היא החלטה נפרדת שלכם.

## מה אמור לצאת בסוף

| פריט | ערך |
|---|---|
| קומיט המקור (קבוע) | `1579c0ed48ab4221fc4fdb1cbefa7881b8dca104` (מיזוג PR #19 ל-develop) |
| שם הקובץ | `M17Link-Preview-1-RC1-1579c0ed48ab.bin` |
| גודל | 697,356 בתים |
| SHA-256 | `9cccd8fc258a3dd593c1e77bd26a05cb69f8f826c83e46997418b38b6339cd6e` |
| מיקום | `C:\M17Link\RC1-1579c0ed48ab\` |

הערכים האלה לא כתובים בסקריפט: הם נקראים מ-`FINAL_BUILD_EVIDENCE.json` שליד הסקריפט. הסקריפט משווה אליהם ולא מאפשר
"לקבל" טביעה אחרת.

## דרישות מוקדמות (פעם אחת)

1. Windows 10 (גרסה 22H2) או Windows 11, עם חיבור לאינטרנט (github.com ו-ghcr.io).
2. כ-2 GB פנויים בכונן C. ההורדות הן בערך 350 MB.
3. WSL2 עם Ubuntu 24.04. אם עוד אין לכם, פתחו **PowerShell כמנהל** והריצו:

```powershell
wsl --install -d Ubuntu-24.04
```

הפעילו את המחשב מחדש, פתחו "Ubuntu 24.04" מתפריט התחל, ובחרו שם משתמש וסיסמה (הסיסמה נדרשת פעם אחת להתקנת כלים).

## הבנייה

1. חלצו את `M17Link-Preview-1-RC1.zip` אל `C:\M17Link\` (כך שתהיה תיקייה `C:\M17Link\M17Link-Preview-1-RC1\`).
2. פתחו את Ubuntu והעתיקו את ערכת הבנייה למערכת הקבצים של Linux (בנייה תחת `/mnt/c` איטית ונחסמת בסקריפט):

```bash
mkdir -p ~/rc1-kit && cp /mnt/c/M17Link/M17Link-Preview-1-RC1/build-kit/* ~/rc1-kit/ && cd ~/rc1-kit
```

3. הריצו (יבקש את סיסמת Ubuntu פעם אחת, להתקנת git, make, curl ו-python3 אם חסרים):

```bash
sh build_rc1.sh --install-deps
```

הריצה נמשכת כמה דקות. היא עוברת שבעה שלבים ומדפיסה בשלב 6 שורת `[PASS]` לכל בדיקה: קומיט, טביעה (פעמיים, משתי
בניות), גודל, משתני הבנייה והדגלים, toolchain, Flash, RAM, שער המחסנית, מחסנית לכל משימה, אזהרות, רמות Audio Test
ואבחון. בסוף:

```
PASS: M17Link-Preview-1-RC1-1579c0ed48ab.bin
  bytes    697356
  SHA-256  9cccd8fc258a3dd593c1e77bd26a05cb69f8f826c83e46997418b38b6339cd6e
  folder   /mnt/c/M17Link/RC1-1579c0ed48ab
```

4. בדיקה חוזרת בווינדוס: פתחו את `C:\M17Link\RC1-1579c0ed48ab\` ולחצו פעמיים על `VERIFY_RC1_IMAGE.bat`. צריך להופיע
`PASS: the file matches the final-build evidence`. אפשר גם ידנית, בחלון cmd (התוצאה צריכה להיות זהה לטביעה בטבלה למעלה):

```bat
certutil -hashfile C:\M17Link\RC1-1579c0ed48ab\M17Link-Preview-1-RC1-1579c0ed48ab.bin SHA256
```

5. (לא חובה) להוסיף את הקובץ לחבילה: העתיקו אותו אל `C:\M17Link\M17Link-Preview-1-RC1\firmware\` והריצו שם
`VERIFY_RC1_IMAGE.bat`.

## מה נשאר בתיקייה

| קובץ | מה זה |
|---|---|
| `M17Link-Preview-1-RC1-1579c0ed48ab.bin` | הקושחה |
| `FINAL_BUILD_EVIDENCE.json` | הראיה הסופית מהבנייה ב-27A (קומיט, טביעה, גודל, דגלים, מחסנית) |
| `LOCAL_BUILD_EVIDENCE.json` | מה שנמדד אצלכם, עם `"result": "MATCH"` |
| `SHA256SUMS.txt` | טביעות של שלושת הקבצים |
| `VERIFY_RC1_IMAGE.bat` | בדיקה חוזרת בווינדוס |

## אם משהו נכשל

| הודעה | מה לעשות |
|---|---|
| `missing: ...` | להריץ שוב עם `--install-deps` |
| `build inside the Linux file system` | לעבוד מ-`~/rc1-kit`, לא מ-`/mnt/c/...` |
| שגיאת רשת ב-clone, ב-RadioFoundry או ב-toolchain | לבדוק חיבור (github.com, ghcr.io) ולהריץ שוב; הורדות שהושלמו נשמרות |
| `toolchain layer digest mismatch` | ההורדה פגומה או שונה: לא להמשיך; למחוק את `~/m17link-rc1-1579c0ed48ab/fw/dl` ולהריץ שוב |
| `[FAIL] ...` בשלב 6 ו-`does not match the final-build evidence` | **לא להשתמש בקובץ**. שום קובץ לא הועתק ל-`C:\M17Link`. לשמור את `~/m17link-rc1-1579c0ed48ab/LOCAL_BUILD_EVIDENCE.json` ואת `build.log` ולבדוק |

ריצה חוזרת משתמשת בתיקיית העבודה הקיימת (`~/m17link-rc1-1579c0ed48ab`). לבנייה נקייה לגמרי: `--work ~/rc1-clean`.

## רישוי

הקושחה מקשרת את c2fx. רישיון טבלת 3200 שלה (ערכים מ-Codec 2, LGPL-2.1) עדיין פתוח. לכן הקובץ מיועד רק להערכה הפרטית
שלכם ולרדיו שלכם: לא לפרסם, לא לשתף ולא להעביר הלאה.

</div>
