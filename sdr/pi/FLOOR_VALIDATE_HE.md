# נוהל מפעיל: השוואת אומדי רצפת הרעש (קליטה בלבד)

הכלי `m17link_sdr.floor_validate` **רק מקשיב**: לא משדר, לא מפעיל את ה-Gateway, לא שולח הודעות Telegram, ולא כותב
תכונות שידור ב-Pluto. את השידור עושה ה-DM32 שלך (הרדיו המורשה שלך, בהפעלה רגילה, בנתיב מוחלש או עומס דמה).
תוצאות ממקור `pluto` מתויגות HARDWARE; ממקור `file` – FILE_REPLAY; ממקור `synthetic` – SYNTHETIC.

## מה משווים (ארבעה מצבים, ריצה אחת לכל מצב)

| מצב | אומד | הגברה |
|---|---|---|
| `wide_agc` | הרחב המקורי (בסיס ההשוואה) | AGC (`slow_attack`) |
| `passband_agc` | החדש, מודע-פס | AGC |
| `passband_manual` | החדש | ידנית, 40 dB |
| `local_manual` | ייחוס מעבדה 18–35 kHz (אבחוני בלבד) | ידנית, 40 dB |

אופציונלי: `local_agc` (אותו ייחוס מעבדה עם AGC).

## לפני שמתחילים
1. אין שום תהליך אחר שמחזיק את ה-Pluto (עצור את ה-Gateway / סקריפט הגשר). אין שידור מה-Pluto.
2. `cd ~/DM32-M17-Link && source .venv/bin/activate && export M17LINK_LIB=$PWD/build/core/libm17link.so PYTHONPATH=sdr:host/sdk/python`
3. הכן 6–10 הודעות בדיקה קצרות במכשיר ה-DM32 (טקסט זהה לכל ריצה) ונתיב RF מוחלש.
4. רשום: `vcgencmd get_throttled` (צפוי `0x0`), טמפרטורה, ושעה.

## הרצה (≈ 2 דקות לכל מצב)
```bash
python -m m17link_sdr.floor_validate --source pluto --uri ip:192.168.2.1 --channel-hz 431850000 \
  --rate 1000000 --lo-offset-hz 50000 --rf-bandwidth-hz 200000 --manual-gain-db 40 \
  --duration 120 --prompt --out ~/floor_validate_$(date +%Y%m%d_%H%M)
```
לפני כל מצב הכלי מבקש Enter. לחץ Enter ושדר **באותו קצב ובאותו סדר** הודעות DM32 לאורך 120 השניות:
הודעה בשנייה 10, 25, 40, 55, 70, 85 (±3 ש'), ובין ההודעות שקט. בין המצבים אל תשנה כלום בנתיב ה-RF.
כדי להשוות הוגן – הדבק בנתיב וברמת השידור זהים בכל ארבעת המצבים.

## מה מתקבל
`floor_validate.json`, `floor_validate_summary.csv` (שורה לכל מצב), `floor_validate_transitions.csv` (מעברי מצב),
`floor_validate_series.csv` (סדרת זמן ב-10 Hz: מצב, busy, אמינות, מספר ביטי ייחוס, רצפת רעש, CNR, מצב AFC, איפוסים, הגברה).

שדות עיקריים בסיכום: `busy_pct`, `idle_pct`, `floor_reliable_pct`, `ref_bins`, `noise_floor_dbfs_last`, `gain_changes`
(מקריאת ה-Pluto כל קריאה; ≥0.5 dB), `floor_resets` (איפוסי רצפה אוטומטיים), `afc_state_share`, `valid_messages`,
`return_to_idle_after_message_s` (זמן מהודעה תקפה עד חזרה ל-IDLE), `cpu_load_of_realtime_pct`, `peak_rss_mb`.

## איך לקרוא
* `wide_agc`: צפוי `idle_pct` נמוך מאוד (תפוס תמיד) – אם לא, הבעיה לא משוחזרת בתנאים שלך.
* `passband_*`: צפוי `idle_pct` גבוה, `valid_messages` שווה למספר ההודעות שנשלחו, `return_to_idle_after_message_s` סביב 0.5 ש'
  (זמן ה-hang של M17), `floor_reliable_pct` קרוב ל-100%.
* `passband_agc`: `floor_resets` > 0 לאחר הודעות הוא תקין (ה-AGC זז). `floor_resets` ללא `gain_changes` מתאים → חשוד (מפריע רחב-פס?).
* `local_manual`: השוואה בלבד. הוא עיוור כשערוץ שכן תפוס – אל תסיק ממנו על זיהוי תפוס.
* אם `floor_reliable_pct` נמוך לאורך זמן: הצג את `ref_bins`; הרחב `--rf-bandwidth-hz` או שנה `--lo-offset-hz`.

שלח למפתחים את תיקיית הפלט כולה + רישום ה-throttle. **אל תעלה הקלטות פרטיות ל-git.**

## ללא חומרה (בדיקה עצמית)
```bash
python -m m17link_sdr.floor_validate --source synthetic --out /tmp/fv      # SYNTHETIC, כולל AGC מדומה
python -m m17link_sdr.floor_validate --source file --file rec.sigmf-meta --modes wide_agc,passband_manual --out /tmp/fv
```
