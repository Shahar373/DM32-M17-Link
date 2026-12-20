# התקנת oldsdr-sim (סימולציה בלבד)

**מה זה:** Gateway עם ממשק בעברית, DM32 מדומה ומכשיר שטח אחד (4X1ABC). אין חומרה, אין שידור RF, אין טלגרם אמיתי (mock). כל מסך מסומן SIMULATED.

## 1. אימות הארכיון
```bash
sha256sum -c m17link-vgw-oldsdr-sim-*.tar.gz.sha256
tar xzf m17link-vgw-oldsdr-sim-*.tar.gz && cd m17link-vgw-oldsdr-sim-*/
```

## 2. התקנה (דורש Python 3.11+, cmake ו-gcc)
```bash
sudo ./deployment/raspberry-pi/install.sh --profile oldsdr-sim
```

## 3. הרצה: DM32 מדומה ומכשיר שטח אחד
```bash
sh ./deployment/raspberry-pi/run-sim-dm32.sh
```
פתחו http://127.0.0.1:8481/ (ב-SSH: `ssh -L 8481:127.0.0.1:8481 <pi>`). הממשק נפתח בעברית; החלפת שפה בתפריט נשמרת בדפדפן. עצירה: Ctrl+C.

## 4. מה לנסות
- עמוד `/radio`: מצב ה-DM32 המדומה והיכולות שלו.
- שליחת הודעה ל-4X1ABC: מצבים לפי ראיות (לא "נמסר" בלי קבלה).
- מפה: מיקום המכשיר המדומה מתעדכן, מסלול מקווקו לפי זמן קבלה.

## 5. גבולות
אין שידור, אין חומרה, אין קול דיגיטלי. מגבלת `max_tx_per_hour = 120` נשארת (K50).
בעיות: `./deployment/raspberry-pi/collect-evidence.sh`. הסרה: `sudo ./deployment/raspberry-pi/uninstall.sh`.
