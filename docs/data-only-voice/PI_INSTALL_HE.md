<!-- SPDX-License-Identifier: MIT -->
# בדיקת תוכנה על ה-Raspberry Pi 5 (ללא רדיו, ללא SDR, ללא טלגרם)

**מטרה:** לוודא שה-Pi מסוגל להמיר קול (OGG/Opus ↔ Codec2 ↔ M17), ליצור ולקבל אות M17 סינתטי, ולהריץ העברת DATA ONLY בלולאה
מקומית. **שום דבר לא משודר, לא מתחבר למכשיר ולא שולח הודעה בטלגרם.** הבדיקה אורכת כ-2 דקות (עם `--long` כ-4).
תוצאה חיובית מקבלת את התווית `PI_VERIFIED` (תוכנה בלבד, נתונים סינתטיים). היא **אינה** הוכחה שהקול עובד בין DM32 ל-Gateway.

## 1. דרישות
- Raspberry Pi 5 עם Debian 13 (ARM64), חיבור אינטרנט רק להתקנת חבילות.
- המאגר משוכפל, ענף `feature/data-only-voice` (או `develop` אחרי מיזוג).

## 2. התקנת חבילות
```bash
sudo apt update
sudo apt install -y git python3 python3-numpy ffmpeg libopus0 libcodec2-1.2 build-essential cmake
```
ודאו ש-`ffmpeg` כולל מקודד Opus: `ffmpeg -hide_banner -encoders | grep -i opus` (אמור להופיע `libopus`).

## 3. הרצה
```bash
cd ~/DM32-M17-Link
git fetch origin && git checkout feature/data-only-voice
bash datavoice/pi/run_pi_validation.sh
```
אפשרויות: `--quick` (קצר יותר), `--long` (גם הקלטה של 30 שניות ומבחן עומס של דקה).

הסקריפט: בודק תלויות; בונה את הספרייה המקומית אם חסרה; מריץ את הבדיקות; יוצר קובץ `dv_pi_report_<שם>_<תאריך>.zip`.

## 4. מה מופיע בתוצאה
כל שורה היא `[PASS]`, `[FAIL]`, `[WARN]` או `[SKIP]`:

| בדיקה | משמעות |
|---|---|
| audio conversion | המרת WAV ו-OGG/Opus ל-PCM ובחזרה |
| A | PCM → Codec2 3200/1600 → PCM, כולל זמן ביצוע מול זמן אמת |
| B | חלוקה למסגרות M17, כולל מסגרות חסרות, כפולות, בסדר שגוי והפסקת שידור |
| C | אות IQ סינתטי של M17 → מקלט → מסגרות; ספירת אובדן מסגרות |
| D | הנתיב המלא: OGG → M17 → IQ → מקלט → OGG |
| E | וקטורי הזהב של Codec2 עוברים IQ ומתקבלים ללא שגיאת סיביות |
| F | מפענח נקודה-קבועה של הרדיו (דורש `tools/audio-lab/build_native.sh`; אחרת `SKIP`, וזה תקין) |
| recording lengths | הקלטות של 1, 5, 10, 15 שניות (ו-30 עם `--long`) |
| DATA ONLY loopback | העברת 1000 בתים בערוץ מדומה עם אובדן וכפילויות; נמסר פעם אחת בדיוק |
| DATA ONLY throughput | קצב אפקטיבי מדומה לגדלים שונים |

קוד היציאה: `0` הכול עבר, `1` בדיקה נכשלה, `2` חסרה תלות.

## 5. מה לשלוח חזרה
את קובץ ה-zip שנוצר (`dv_pi_report_*.zip`). הוא מכיל נתוני מערכת (דגם, זיכרון, טמפרטורה), תוצאות כל בדיקה וזמני ריצה.
אין בו אודיו אמיתי, סיסמאות או פרטי טלגרם.

## 6. אם משהו נכשל
| סימפטום | פעולה |
|---|---|
| `ffmpeg: Opus encoder FAIL` | `sudo apt install ffmpeg libopus0` |
| `libcodec2 FAIL` | `sudo apt install libcodec2-1.2` |
| `m17link core library FAIL` | `cmake -S . -B build && cmake --build build -j4` |
| חריגה בטמפרטורה / `throttled` שונה מ-`0x0` | קירור ומקור מתח מתאימים, ואז הרצה חוזרת |
| בדיקה אחרת נכשלה | שלחו את ה-zip כפי שהוא |


## יעד מאומת: Debian 13 (trixie) ARM64, Python 3.13.5

- `pi_check.py` רושם את גרסת Python והארכיטקטורה, ומציג **WARN** אם זה לא aarch64 עם Python 3.13.x (הבדיקות עדיין רצות).
- ב-GitHub Actions רץ עבור זה ה-job `debian13-arm64` (מכולת `debian:trixie` על runner מסוג ARM64) באותו סט בדיקות.
  זו **אינה** בדיקה על Raspberry Pi פיזי ולכן התווית היא HOST_VERIFIED ולא PI_VERIFIED.
- בדיקות end-to-end בשרשרת סינתטית (טלגרם->IQ->קליטה, PTT מדומה->OGG, פגמי ערוץ) נכללות עכשיו בהרצה.
