# התקנת M17Link Gateway על Raspberry Pi (גרסת סימולציה בעברית)

- קומיט מקור: `f79cfa1` (develop, כולל PR #65)
- ארכיון: `m17link-vgw-oldsdr-sim-0.1.0-f79cfa1.tar.gz`, בדיקת SHA256 בקובץ `.sha256` (הבנייה שחוזרת נותנת אותו hash)

## שלבים
1. העתיקו את שני הקבצים ל-Pi ובדקו: `sha256sum -c m17link-vgw-oldsdr-sim-0.1.0-f79cfa1.tar.gz.sha256`
2. `tar -xzf m17link-vgw-oldsdr-sim-0.1.0-f79cfa1.tar.gz && cd m17link-vgw-oldsdr-sim-0.1.0-f79cfa1`
3. `sudo ./deployment/raspberry-pi/check-deps.sh` (מדפיס פקודת apt חסרה, לא מריץ אותה)
4. `sudo ./deployment/raspberry-pi/install.sh --profile oldsdr-sim` (מוסיפים `--start` להפעלה)
5. פתחו `http://<כתובת ה-Pi>:8480`. הממשק בעברית, עם DM32 מדומה ומכשיר שטח אחד.

## ברירות מחדל בטוחות (לא לשנות בלי אימות חומרה)
- שידור פיזי כבוי (`tx_enabled = false`).
- קול ישיר `voice_rx` ו-`voice_tx` כבויים. הפעלה רק אחרי שלבי V1–V8 ב-`docs/post-rc1/DM32_DIRECT_VOICE.md` (במאגר).
- שיתוף מיקום כבוי.

## נבדק
Dry-run של ההתקנה עבר (HOST בלבד: בלי systemd, בלי Pi, בלי חומרה). עדכון: `upgrade.sh`, חזרה: `rollback.sh`.
