# חבילת אימות קליטה ל-Raspberry Pi (קליטה בלבד)

החבילה הזו בודקת את מקלט ה-SDR של M17Link על Raspberry Pi אמיתי. היא **לא משדרת**: היא לא פותחת buffer
שידור, לא כותבת ל-flash, ל-EEPROM או ל-`xo_correction` של ה-Pluto, לא משנה קונפיגורציה של ה-gateway ולא שולחת
הודעות Telegram. הגדרות שהיא קובעת במכשיר (LO, קצב דגימה, הגבר, רוחב סרט) תקפות רק לריצה הנוכחית, עד שהמכשיר
נפתח מחדש.

| שלב | מה הוא בודק | חומרה | התווית של התוצאה |
|---|---|---|---|
| A | תלויות, התאמה ביט-לביט לליבה, ביצועים וריצת סיבולת בזמן אמת על ה-Pi | אין | SYNTHETIC על ה-Pi, כלומר PI_VERIFIED כשהשלב עובר |
| B | קליטה חיה מה-Pluto עם הקלטת IQ, ואחר כך ניתוח לא מקוון של ההקלטה | Pluto, קליטה בלבד | HARDWARE לקליטה, FILE_REPLAY לניתוח |

## 1. הכנה (פעם אחת)

```bash
sudo apt-get install -y python3-numpy python3-venv git
```

```bash
git clone https://github.com/Shahar373/DM32-M17-Link.git ~/DM32-M17-Link
```

```bash
cd ~/DM32-M17-Link && cmake -S . -B build && cmake --build build --target m17link_core
```

לשלב B צריך גם את SoapySDR עם מודול ה-Pluto:

```bash
sudo apt-get install -y python3-soapysdr soapysdr-module-plutosdr
```

## 2. שלב A, בלי חומרה (כ-15 דקות)

```bash
cd ~/DM32-M17-Link && sdr/pi/rx_validate.sh
```

הסקריפט כותב תיקייה בשם `~/m17link-rx-validation-<תאריך>` וקובץ `.tar.gz` שלידה. קוד היציאה הוא 0 אם כל השלבים
עברו. ב-`steps.txt` מופיע קוד היציאה של כל שלב.

מה לבדוק בתוצאות:

- `compat.json`: כל הבדיקות `ok`.
- `bench_realtime.json`: אין backlog שגדל אצל אף אחד משני המקלטים ב-1 MS/s.
- `endurance.json`: כל ההודעות פוענחו, ואין אף הודעה שפוענחה עם תוכן שגוי.
- `system.txt`: הטמפרטורה ו-`throttled=0x0`. אם הערך שונה מאפס, ה-Pi הואט בגלל חום או מתח, והמדידה לא תקפה.

## 3. שלב B, קליטה חיה (Pluto, קליטה בלבד)

1. **לפני הכול:** אם שירות של M17Link רץ על אותו Pi, הוא מחזיק את ה-Pluto. מצאו אותו ועצרו אותו. הסקריפט מסרב
   לרוץ (`DEVICE_BUSY`) כל עוד מישהו אחר מחזיק במכשיר.

   ```bash
   systemctl list-units --type=service | grep m17link
   ```

   ב-gateway השמות הם `m17link-vgw.service`, `m17link-gateway.service` ו-`m17link-sdr.service`. עצרו את מה שרץ, למשל:

   ```bash
   sudo systemctl stop m17link-vgw.service
   ```

2. העתיקו את קובץ הדוגמה וקבעו בו את `channel_hz`:

   ```bash
   cp sdr/pi/rx_validation.toml.example ~/rx_validation.toml && nano ~/rx_validation.toml
   ```

   כל שדה `enabled` חייב להישאר `false`. אם יש בקובץ `enabled = true` הסקריפט מסרב לרוץ, וכך גם אם `channel_hz`
   הוא 0.

3. הריצו את שלב A ואת שלב B יחד, 10 דקות קליטה:

   ```bash
   cd ~/DM32-M17-Link && sdr/pi/rx_validate.sh --live ~/rx_validation.toml --i-confirm-receive-only --minutes 10
   ```

   הסקריפט מבצע את הפעולות הבאות:
   - `hw-inspect`: קריאה בלבד מה-Pluto.
   - `run --source pluto --receiver modem --no-telegram`: מקליט את 10 הדקות הראשונות של IQ (עד 600 שניות).
   - ניתוח לא מקוון של כל הקלטה: `replay` דרך שני המקלטים (`baseline` ו-`modem`), `calibration-report` ו-`analyze --psd`.

   במהלך הריצה אפשר לשדר מה-DM32 הודעות בדיקה `TEST 001` עד `TEST 020`. זה נוהל השידור שלכם, מתוך
   LAB_VALIDATION_HE.md, והוא לא חלק מהחבילה. החבילה רק קולטת.

4. הפעילו מחדש את מה שעצרתם, למשל:

   ```bash
   sudo systemctl start m17link-vgw.service
   ```

ה-tarball **לא כולל** את קובצי ה-IQ (`*.sigmf-data`), כי אלה הקלטות פרטיות שלכם. כדי לכלול אותם:

```bash
KEEP_IQ=1 sdr/pi/rx_validate.sh --live ~/rx_validation.toml --i-confirm-receive-only --minutes 10
```

מה לבדוק:

- `replay_baseline_*.json` מול `replay_modem_*.json`: כמה הודעות פענח כל מקלט מאותה הקלטה. זו השוואה זוגית על
  אות אמיתי.
- `calibration_*.json`: השגיאה בתדר, ב-Hz. זו השגיאה המשולבת של המשדר ושל ה-Pluto (ראו סעיף 4).
- `psd_*.json`: הערך `channel_flatness_db` צריך להיות קטן מכ-1 dB בכניסה שקטה.

## 4. כיול תדר לכל מכשיר (בלי שינוי קבוע בחומרה)

הכלים שומרים פרופיל רק כקובץ JSON במחשב, בתיקייה `~/.config/m17link/calibration` (או בנתיב שב-`$M17LINK_CALIBRATION_DIR`).
הם לא כותבים כלום ל-Pluto, ל-gateway או לקונפיגורציית ייצור.

1. הריצו את שלב B לפחות שלוש פעמים מול אותו משדר ייחוס, עדיף בזמנים שונים ואחרי שהמכשירים התחממו. כל ריצה
   יוצרת הקלטה אחת, וכל הקלטה היא מדידה אחת.
2. קראו את מספר ה-serial של ה-Pluto מתוך הדוח של `hw-inspect` מהשלב הקודם:

   ```bash
   PLUTO_SERIAL=$(python3 -c "import json,glob; print(json.load(open(sorted(glob.glob('$HOME/m17link-rx-validation-*/hw_inspect.json'))[-1]))['identity']['serial'])") && echo "$PLUTO_SERIAL"
   ```

3. חשבו מההקלטות הערכה חסינה (חציון, פיזור, חריגים). הפרופיל נשמר רק אם יש לפחות 3 מדידות שהפיזור ביניהן קטן
   מ-100 Hz:

   ```bash
   cd ~/DM32-M17-Link && PYTHONPATH=sdr:host/sdk/python python3 -m m17link_sdr calibration-aggregate ~/m17link-rx-validation-*/recordings/*.sigmf-meta --serial "$PLUTO_SERIAL" --save
   ```

4. הציגו את הפרופיל ואת ההגדרה המוצעת. הכלי מציג אותה ולא מחיל אותה:

   ```bash
   cd ~/DM32-M17-Link && PYTHONPATH=sdr:host/sdk/python python3 -m m17link_sdr calibration-show --serial "$PLUTO_SERIAL"
   ```

5. בדיקת הסימן: קבעו את התיקון **רק בקובץ ההגדרות של הריצה** (`ppm` בקובץ `~/rx_validation.toml`), הקליטו שוב
   וחשבו שוב את השגיאה. אחר כך השוו את שתי המדידות:

   ```bash
   cd ~/DM32-M17-Link && PYTHONPATH=sdr:host/sdk/python python3 -m m17link_sdr calibration-sign-check --before 1500 --after 20 --correction 1500
   ```

   התוצאה `SIGN_OK` אומרת שהסימן נכון. `SIGN_INVERTED` אומרת שהתיקון הוחל הפוך, כך שהשגיאה הוכפלה.

שימו לב:

- השגיאה שנמדדת מ-M17 היא השגיאה של **המשדר ושל המקלט יחד**. כדי להפריד ביניהן צריך ייחוס מכויל, כמו מחולל
  CW או מונה תדר.
- התיקון של +3600 Hz שנצפה בעבר הוא תצפית אחת על יחידה אחת. **אין להשתמש בו כברירת מחדל.**

## 5. מה לשלוח בחזרה

שלחו את קובץ ה-`.tar.gz`. הוא כולל את `system.txt` (דגם ה-Pi, מערכת ההפעלה, הטמפרטורה), את כל קובצי ה-JSON ואת
`run.log`. הוא לא כולל טוקנים ולא קובצי IQ, אלא אם הרצתם עם `KEEP_IQ=1`.

## מקור pyadi-iio (ללא SoapySDR)

ב-Debian 13 אין חבילת `soapysdr-module-plutosdr`. השלב החי של `rx_validate.sh` משתמש עכשיו במקור `pluto_iio`
(‏pyadi-iio ישירות, קליטה בלבד, אין כתיבה לשום פרמטר TX). לקבלת SoapySDR: `LIVE_SOURCE=pluto`. פרטים והוכחה שהוצגה
על ידי המפעיל: `sdr/docs/PLUTO_IIO_RECEPTION.md`.
