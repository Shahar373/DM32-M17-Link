<div dir="rtl">

# חבילת סקירה חזותית ותצוגה מקומית ב-Windows

## צילומי מסך

כל הצילומים נלקחו מהסימולטור (SIMULATION), בדפדפן Chromium אוטומטי, ב-commit ‏`eacd1df`. אין בהם נתונים אמיתיים.
מאז נוספה בעמוד ההודעות תיבת סימון "דחוף" (Urgent), שאינה מופיעה בצילומים.

### מחשב שולחני, אנגלית (1440×900, צפיפות פיקסלים 2)

| מסך | קובץ |
|---|---|
| לוח בקרה | [desktop-en-dashboard.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-dashboard.png) |
| אבחון | [desktop-en-diagnostics.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-diagnostics.png) |
| מפה | [desktop-en-map.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-map.png) |
| הודעות | [desktop-en-messages.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-messages.png) |
| רשת | [desktop-en-network.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-network.png) |
| רדיו | [desktop-en-radio.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-radio.png) |
| הגדרות | [desktop-en-settings.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-settings.png) |
| סימולטור | [desktop-en-simulator.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-simulator.png) |
| תחנות | [desktop-en-stations.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-stations.png) |
| טלגרם | [desktop-en-telegram.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-telegram.png) |
| הודעות קול | [desktop-en-voice.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-en-voice.png) |

### טלפון, אנגלית (412×839, צפיפות פיקסלים 2)

| מסך | קובץ |
|---|---|
| לוח בקרה | [mobile-en-dashboard.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/mobile-en-dashboard.png) |
| מפה | [mobile-en-map.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/mobile-en-map.png) |
| הודעות | [mobile-en-messages.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/mobile-en-messages.png) |

### עברית, מימין לשמאל (RTL)

שולחני:

| מסך | קובץ |
|---|---|
| לוח בקרה | [desktop-he-dashboard.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-he-dashboard.png) |
| מפה | [desktop-he-map.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-he-map.png) |
| הודעות | [desktop-he-messages.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/desktop-he-messages.png) |

טלפון:

| מסך | קובץ |
|---|---|
| לוח בקרה | [mobile-he-dashboard.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/mobile-he-dashboard.png) |
| מפה | [mobile-he-map.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/mobile-he-map.png) |
| הודעות | [mobile-he-messages.png](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/docs/screenshots/mobile-he-messages.png) |

## הרצת הסימולטור על Windows, לפני ההתקנה על ה-Pi

הסימולטור רץ על המחשב שלכם בלבד (‏`127.0.0.1`). אין רדיו, אין RF, אין טלגרם אמיתי, ואין צורך בספריית ה-M17 המקומפלת.
הסקריפט [`gateway/scripts/windows/run-sim.ps1`](https://github.com/Shahar373/DM32-M17-Link/blob/feature/gateway/gateway/scripts/windows/run-sim.ps1)
רץ ב-CI על `windows-latest` (בדיקת `-Check`: התקנה, בנייה, הפעלה, בדיקת תקינות, עצירה).

**פעם אחת:**

1. מתקינים Python 3.12 מ-python.org (מסמנים "Add python.exe to PATH").
2. מתקינים Node.js 20 LTS או חדש יותר מ-nodejs.org (נדרש רק לבניית אפליקציית הווב בפעם הראשונה).
3. מתקינים Git for Windows, או מורידים את הענף כ-ZIP מ-GitHub
   (Code ← Download ZIP בענף `feature/gateway`) ופותחים אותו.

**הורדה (ב-PowerShell):**

```powershell
git clone --branch feature/gateway https://github.com/Shahar373/DM32-M17-Link.git $HOME\m17link-src
```

**הפעלה:**

```powershell
cd $HOME\m17link-src
```

```powershell
powershell -ExecutionPolicy Bypass -File gateway\scripts\windows\run-sim.ps1
```

בהרצה הראשונה הסקריפט יוצר סביבה וירטואלית `gateway\.venv-vgw`, מתקין את חבילות הפייתון ובונה את אפליקציית הווב
(כמה דקות). אחר כך הדפדפן נפתח בכתובת `http://127.0.0.1:8480/`. עוצרים ב-Ctrl+C בחלון ה-PowerShell.

**אפשרויות:**

| מה | פקודה |
|---|---|
| פורט אחר | `... run-sim.ps1 -Port 8490` |
| בלי לפתוח דפדפן | `... run-sim.ps1 -NoBrowser` |
| עם מסך כניסה (טוקן מנהל מודפס בחלון) | `... run-sim.ps1 -Auth` |
| בדיקה בלבד: מפעיל, בודק ועוצר | `... run-sim.ps1 -Check` |

**מה לנסות:** בורר השפה (עברית/English), עמוד ההודעות (שליחה, "דחוף", תור), המפה עם תחנות מדומות, עמוד הרדיו (דריכה,
עצירת חירום), ועמוד הסימולטור (ניתוק אינטרנט, ניתוק רדיו, תנועה).

**ניקוי:** הנתונים של הסימולטור נשמרים ב-`%LOCALAPPDATA%\M17Link\vgw-sim`. מוחקים את התיקייה הזו ואת `gateway\.venv-vgw` כדי
להסיר הכול. דבר לא מותקן במערכת עצמה.

</div>
