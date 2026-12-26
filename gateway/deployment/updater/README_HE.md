# שירות עדכון הקושחה ב־Raspberry Pi (מכשיר B)

**לא נבדק על Raspberry Pi ולא עם מכשיר.** נבדק רק בסימולציה במחשב.

## מגבלה חשובה

העדכון עובר דרך ה־Gateway: הוא משחרר את הכבל ומקבל אותו בחזרה. לפי כללי הבטיחות (fp31-contracts גרסה 2) העדכון
**נחסם** מול Gateway שלא מדווח `contracts.fp31 = 2`. נכון ל־2026-12-24 התיקון (S4-1) קיים רק בענף של ה־Gateway
(`0c8fda0`) ועוד לא בענף האינטגרציה. מול Gateway ישן אי אפשר לעדכן מהדפדפן, וזו התנהגות מכוונת.

## התקנה

```bash
sudo sh gateway/deployment/updater/install.sh /path/to/RadioFoundry
```

## ה־Pi של `oldsdr` (ה־Gateway הוא יחידת משתמש)

**לא נבדק על Raspberry Pi.** שם אין משתמש `m17gw`, ולכן מוסיפים את שם המשתמש שמריץ את ה־Gateway:

```bash
sudo sh gateway/deployment/updater/install.sh /path/to/RadioFoundry "$USER"
```

ההתקנה יוצרת את `/run/m17link` בבעלות המשתמש, מריצה את שירות העדכון באותו משתמש (קובץ הנעילה נכתב רק בידי בעליו),
ומעתיקה את `libm17link.so` מחוץ לתיקיית הבית. אחריה מפעילים מחדש את ה־Gateway
(`systemctl --user daemon-reload` ואז `systemctl --user restart 'm17link-gateway@*'`). בהמשך ההוראות, במקום
`m17gw` כותבים את שם המשתמש הזה.

## הכנה, פעם אחת

1. מעתיקים ל־Pi את תיקיית ערכת FP3 שבה נשמר הגיבוי המאומת של מכשיר B (קבצים פרטיים, לא לשתף).
2. רושמים את המכשיר:

```bash
sudo -u m17gw /opt/m17link-updater/venv/bin/python -m m17link_updater --data /var/lib/m17link-updater --tool /opt/m17link-updater/tool register --label B --kit-folder /path/to/kit
```

3. כותבים את היציאה הטורית בקובץ `/var/lib/m17link-updater/config.json`, **באותו נתיב בדיוק** שבו משתמש השער
   (מפתח הנעילה נגזר משם הקובץ): `{"port": "/dev/ttyUSB0"}`.
4. יוצרים token של מנהל לשירות, בקובץ שרק הוא קורא:

```bash
sudo /opt/m17link-gateway/current/venv/bin/m17link-vgw token create updater --role admin --config /etc/m17link-gateway/config.toml
```

```bash
sudo install -D -m 0640 -o root -g m17gw /dev/stdin /etc/m17link-updater/token
```

(מדביקים את ה־token ואז Ctrl-D. אם נתיבי ה־Gateway אצלך אחרים, משתמשים בהם.)

5. מפעילים: `sudo systemctl enable --now m17link-updater` ואז `sudo systemctl restart m17link-vgw`.

## לפני העדכון הראשון: הגרסה שרצה עכשיו

**חשוב.** לפני העדכון הראשון של מכשיר מוסיפים ומאשרים את החבילה של **הגרסה שרצה בו עכשיו**. בלי זה, אם הגרסה
החדשה לא תעלה, המחשב לא יוכל להציע את הקודמת בשמה כגרסה מוכרת. אם זו גרסת FP3 המאושרת, מייבאים אותה מהערכה:

```bash
sudo -u m17gw /opt/m17link-updater/venv/bin/python -m m17link_updater --data /var/lib/m17link-updater --tool /opt/m17link-updater/tool import-fp3 /path/to/kit
```

(גרסה אחרת: `add` עם קובץ ה־zip שלה.) הפקודה מדפיסה SHA-256. מאשרים אותו למכשיר B, ומקלידים את 8 התווים
האחרונים כשמתבקשים:

```bash
sudo -u m17gw /opt/m17link-updater/venv/bin/python -m m17link_updater --data /var/lib/m17link-updater --tool /opt/m17link-updater/tool authorize SHA256 --label B
```

אם שכחת: התוכנה שהייתה במכשיר נשמרת לפני הכתיבה, ומוצעת לשחזור בשם „התוכנה שהייתה במכשיר לפני העדכון”, עם אזהרה
שהמחשב לא מכיר אותה.

## שגרה

מעתיקים חבילה (קובץ zip) אל `/var/lib/m17link-updater/inbox`. בדף העדכון מאשרים את הגרסה, ואז מתחילים.
באישור הגרסה מקלידים את 8 התווים האחרונים של ה־SHA-256 (פעם אחת לכל גרסה ומכשיר). בהתחלת העדכון מופיע מסך סיכום,
ומאשרים בכפתור שנושא את שם המכשיר. מישהו צריך להיות ליד המכשיר כדי לכבות ולהדליק אותו.
אם בסוף כתוב „האתחול לא אושר”, זו לא הצלחה: מדליקים את המכשיר ולוחצים „בדיקת ההתקנה”.

## הרשאות

השירות רץ כמשתמש של השער (`m17gw`). לכן תהליך השער יכול לקרוא את הגיבויים הפרטיים של המכשיר (לא לכתוב אליהם,
בגלל `ProtectSystem=strict`). בקשות עוברות בקבצים תחת `/run/m17link/update`: בלי פורט חדש, ובקשה ישנה מ־30 שניות נזרקת.

**תיקיות הנעילה.** לפני שהיציאה נפתחת, השירות נועל את כל תיקיות הנעילה: אלה שהשער מוסר, וגם
`/var/lib/m17link-gateway/run` של שער Phase 10 אם היא קיימת. אם אחת מהן לא ניתנת לנעילה (אין ל־`m17gw` הרשאה,
או שאינה תיקייה), העדכון נעצר ושום דבר לא נכתב. אם זה קורה, נותנים ל־`m17gw` הרשאת כתיבה לתיקייה ומתחילים שוב.
ההרשאות בהתקנה אמיתית עוד לא נבדקו על Pi.

**שתי תשובות נפרדות.** „ההתקנה הצליחה” עם Gateway שלא חזר: בודקים כבל וחשמל ולוחצים „החזרת הכבל ל־Gateway”.
לא צורבים שוב.
