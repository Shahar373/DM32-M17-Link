# שירות עדכון הקושחה ב־Raspberry Pi (מכשיר B)

**לא נבדק על Raspberry Pi ולא עם מכשיר.** נבדק רק בסימולציה במחשב.

## מגבלה חשובה

כדי לעדכן, השער צריך לשחרר את היציאה הטורית. ממשק ההשאלה הזה (`/api/v1/radio/lease`) עוד לא קיים בשער
(ראו `docs/fp31/s1/requests/002`), ודף העדכון עוד לא מחובר לאפליקציה (`requests/001`, `requests/003`).
עד אז העדכון מהדפדפן אינו שמיש מקצה לקצה. אם השער מחזיק את הכבל, העדכון נעצר עם "היציאה תפוסה" ושום דבר לא נכתב.

## התקנה

```bash
sudo sh gateway/deployment/updater/install.sh /path/to/RadioFoundry
```

## הכנה, פעם אחת

1. מעתיקים ל־Pi את תיקיית ערכת FP3 שבה נשמר הגיבוי המאומת של מכשיר B (קבצים פרטיים, לא לשתף).
2. רושמים את המכשיר:

```bash
sudo -u m17gw /opt/m17link-updater/venv/bin/python -m m17link_updater --data /var/lib/m17link-updater --tool /opt/m17link-updater/tool register --label B --kit-folder /path/to/kit
```

3. כותבים את היציאה הטורית בקובץ `/var/lib/m17link-updater/config.json`, **באותו נתיב בדיוק** שבו משתמש השער
   (מפתח הנעילה נגזר משם הקובץ): `{"port": "/dev/ttyUSB0"}`.
4. מפעילים: `sudo systemctl enable --now m17link-updater` ואז `sudo systemctl restart m17link-vgw`.

## שגרה

מעתיקים חבילה (קובץ zip) אל `/var/lib/m17link-updater/inbox`. בדף העדכון מאשרים את הגרסה, ואז מתחילים.
בשני הצעדים מקלידים את 8 התווים האחרונים של ה־SHA-256. מישהו צריך להיות ליד המכשיר כדי לכבות ולהדליק אותו.

## הרשאות

השירות רץ כמשתמש של השער (`m17gw`). לכן תהליך השער יכול לקרוא את הגיבויים הפרטיים של המכשיר (לא לכתוב אליהם,
בגלל `ProtectSystem=strict`). בקשות עוברות בקבצים תחת `/run/m17link/update`: בלי פורט חדש, ובקשה ישנה מ־30 שניות נזרקת.
