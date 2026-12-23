<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# התקנת שער M17Link על oldsdr, צעד אחר צעד

המדריך מתאים ל-Raspberry Pi 5 עם Debian 13, כשהשער הנוכחי (RSP1B, קליטה בלבד) כבר עובד. הגרסה החדשה מותקנת **ליד** הקיימת. התוכנה, ההגדרות, מסד הנתונים, ההקלטות, הטוקן של טלגרם ו-Tailscale אינם משתנים.

**חשוב לדעת:** ההתקנה נבדקה במחשב פיתוח בלבד, ועדיין לא על ה-Pi. לכן יש גיבוי לפני כל מעבר, וחזרה לאחור בפקודה אחת.

את הפקודות מריצים כמשתמש הרגיל, בלי `sudo`, חוץ מהמקומות שבהם הוא כתוב.

## 1. הורדת הקוד לתיקייה חדשה

</div>

```bash
cd ~/m17link && git clone --branch integration/fp3-gateway https://github.com/Shahar373/DM32-M17-Link.git src-fp3
```

```bash
alias m17gw=~/m17link/src-fp3/gateway/deployment/oldsdr/m17gw
```

<div dir="rtl">

הקיצור `m17gw` קיים רק בחלון הנוכחי. בחלון חדש מריצים שוב את השורה השנייה.

## 2. בדיקה לפני שנוגעים

</div>

```bash
m17gw preflight
```

<div dir="rtl">

הבדיקה רק קוראת. היא לא פותחת את הרדיו או את המקלט ולא שולחת דבר. בכל שורה:

- **OK** – תקין.
- **WARN** – אפשר להמשיך, אבל משהו לא יעבוד. בשורה כתוב מה.
- **FAIL** – צריך לתקן קודם. ברוב המקרים כתובה הפקודה.

אם חסרות חבילות:

</div>

```bash
sudo apt install cmake build-essential python3-venv ffmpeg libcodec2-1.2 libopus0
```

<div dir="rtl">

## 3. בניית הגרסה

</div>

```bash
m17gw build --out ~/m17link
```

<div dir="rtl">

הבנייה צריכה אינטרנט ו-Node 20, ובסופה מודפס שם הקובץ. אפשר לבנות גם במחשב אחר ולהעתיק את הקובץ ל-Pi.

## 4. התקנה ליד הגרסה הקיימת

</div>

```bash
m17gw install ~/m17link/m17link-vgw-*.tar.gz
```

<div dir="rtl">

הפקודה בודקת שהקובץ שלם, מתקינה, ובודקת שהגרסה עולה. השער שרץ כרגע ממשיך לעבוד. בסוף מודפס השם המלא של הגרסה. בהמשך המדריך הוא מופיע כ-`NAME`.

## 5. מעבר לגרסה החדשה, עם אותו מקלט

</div>

```bash
m17gw preflight --profile rsp1b
```

```bash
m17gw activate NAME --profile rsp1b --start
```

<div dir="rtl">

הגרסה החדשה משתמשת בקובץ ההגדרות הקיים שלכם, `~/m17link/rsp1b-gateway.toml`. לפני המעבר נוצר גיבוי. אם הגרסה החדשה לא עונה בתוך 40 שניות, הכלי מחזיר לבד את הקודמת.

בדקו באתר, באותה כתובת כמו תמיד: ההודעות הישנות, התחנות, המפה וההקלטות במקומן, והודעה חדשה מהשטח מגיעה פעם אחת.

אחרי הפעלה מחדש של ה-Pi יעלה השירות **הישן**. כשאתם מרוצים מהחדש:

</div>

```bash
systemctl --user disable m17link-rsp1b-rx.service && systemctl --user enable m17link-gateway@rsp1b.service
```

<div dir="rtl">

## 6. חזרה לגרסה הקודמת

</div>

```bash
m17gw rollback --start
```

<div dir="rtl">

הנתונים נשארים. אם הכלי כותב שהתוכנה הקודמת לא תעלה עם ההגדרות הנוכחיות, מוסיפים `--config`: כך חוזר קובץ ההגדרות מרגע המעבר, והקובץ החדש נשמר בגיבוי. אם התוכנה הישנה כותבת שמסד הנתונים חדש מדי, מוסיפים `--database`. כך חוזר גם הגיבוי שנעשה לפני המעבר, ומה שהתקבל מאז נשמר בגיבוי נפרד. אם כבר העברתם את ההפעלה האוטומטית לשירות החדש, החליפו בין שני השמות בפקודה מסעיף 5.

## 7. חיבור הרדיו DM32 (SHAHARG1)

> **זהירות.** קו הנתונים של הכבל הוא גם קו השידור של הרדיו. לפני שמחברים: עומס דמה על הרדיו, הספק נמוך, ויד על התקע. אם הרדיו משדר כשלא ביקשתם, שלפו את הכבל.

1. ברדיו עצמו: אות קריאה `SHAHARG1`, הערוץ וה-CAN שבהם משתמש SHAHAR-1. השער אינו מכוון את הרדיו, ואינו יודע אם החליפו בו ערוץ.
2. חברו את הכבל ובקשו את שמו הקבוע:

</div>

```bash
m17gw serial
```

<div dir="rtl">

3. אם כתוב שאין הרשאה, הריצו את הפקודה הבאה, ואז התנתקו והתחברו שוב:

</div>

```bash
sudo usermod -aG dialout $USER
```

<div dir="rtl">

4. צרו קובץ הגדרות. `dm32` מפעיל את הרדיו לבדו, ו-`dual` מפעיל את הרדיו ואת ה-RSP1B יחד:

</div>

```bash
m17gw config dual
```

<div dir="rtl">

5. ערכו את `~/m17link/dual-gateway.toml`: העתיקו לשורת `port` את השורה מסעיף 2, ואת החלק `[telegram]` מקובץ ההגדרות הקיים. השאירו `tx_enabled = false`.
6. בדקו והפעילו:

</div>

```bash
m17gw preflight --profile dual
```

```bash
m17gw activate NAME --profile dual --start
```

<div dir="rtl">

7. עברו על שלבים B עד D ב-[רשימת הבדיקות](HARDWARE_ACCEPTANCE.md), לפי הסדר. רק אחרי שלב B משנים ל-`tx_enabled = true`. גם אז לא יוצא שידור עד שמנהל מאשר בעמוד **רדיו**, והרדיו עצמו מאשר Host TX.

### HD דרך הרדיו (ניסיוני)

צריך את הקושחה `m17link-fp3-full`, שעדיין לא נוסתה ברדיו אמיתי. ההגדרות נמצאות ב-`dual-gateway.toml` וב-`dm32-gateway.toml`, וכולן כבויות:

| רוצים | משנים |
|---|---|
| לשמוע ולהקליט שיחות HD LIVE דרך הכבל | `enabled = true` תחת `[hdlive]` |
| לדבר מהדפדפן ולשלוח הקלטות ב-HD LIVE | גם `transmit = true` תחת `[hdlive]` |
| שהודעות קוליות מטלגרם ייצאו ב-HD LIVE במקום ב-M17 | גם `outbound = "imbe_4400"` תחת `[hdlive]` |
| לשלוח קבצים וטקסט ב-HD DATA | `enabled = true` ו-`transmit = true` תחת `[hddata]` |
| שכל זה ישודר באמת | `real_transmit = true` בחלק המתאים, רק אחרי שלב E ב-[רשימת הבדיקות](HARDWARE_ACCEPTANCE.md) |

גם אז לא יוצא שידור בלי `tx_enabled = true`, בלי אישור של מנהל בעמוד **רדיו**, ובלי Host TX ברדיו עצמו. הרדיו צריך להיות במצב המתאים (HD DATA או HD LIVE); השער אינו יכול לשנות אותו. כשמשהו חסר, האתר כותב מה.

## 8. הגדרות שכדאי להכיר

> **לפני שמוסיפים `[hddata]` לקובץ `rsp1b-gateway.toml`:** הגרסה הישנה קוראת את אותו קובץ, ולא תעלה אם יש בו חלק שהיא לא מכירה. הוסיפו אותו רק אחרי המעבר לגרסה החדשה (סעיף 5), ורק אחרי שהעברתם אליה את ההפעלה האוטומטית.

| רוצים | משנים |
|---|---|
| לקלוט גם HD LIVE ו-HD DATA דרך ה-RSP1B (ניסיוני) | `hd_live = true` ו-`hd_data = true` תחת `[radio.rsp1b]`, וגם `enabled = true` ו-`source = "rsp1b"` תחת `[hddata]` |
| לשמוע שיחות HD LIVE ולדבר בהן | ספריית IMBE שבניתם בעצמכם. היא אינה מסופקת, מסיבות רישוי. כתבו את הנתיב שלה בקובץ `~/m17link/gateway.env`, בשורה `M17LINK_HD_MBE=/path/to/library.so`. בלעדיה השיחות נשמרות ואי אפשר לנגן אותן |
| קבצים בטלגרם | `telegram = true` תחת `[hddata]`, ו-`forward_files = true` ביעד |
| סיכום סוללה בטלגרם | `forward_telemetry = true` ביעד. אין בו מיקום |
| שצ'אט יכתוב רק לתחנות מסוימות | `send_stations = ["SHAHAR-1"]` ביעד |

## 9. להשאיל את ה-RSP1B לתוכנה אחרת

במצב `rsp1b`:

</div>

```bash
m17gw sdr release
```

```bash
m17gw sdr reclaim
```

<div dir="rtl">

במצב `dual` עושים זאת באתר: **רדיו**, ואז כרטיס המקלטים. ה-DM32 ממשיך לעבוד בזמן ההשאלה.

## 10. כשמשהו לא עובד

</div>

```bash
m17gw status
```

```bash
m17gw logs
```

<div dir="rtl">

`logs` שומר תיקייה עם היומן ועם תוצאת הבדיקה. גם בעמוד **אבחון** אפשר להוריד קובץ, בלי טוקנים, וכברירת מחדל בלי מיקומים. קראו את הקובץ לפני שמשתפים: יש בו אותות קריאה.

## 11. להכיר את האתר בלי רדיו

</div>

```bash
m17gw config sim
```

```bash
m17gw activate NAME --profile sim --start
```

<div dir="rtl">

הכול מדומה, והנתונים נשמרים בתיקייה נפרדת. הכניסה דורשת טוקן חדש, שיוצרים כך:

</div>

```bash
cd ~/m17link/gateway-current && M17LINK_VGW_VENDOR=$PWD/vendor M17LINK_LIB=$PWD/lib/libm17link.so venv/bin/python -m m17link_vgw token create me --role admin --config ~/m17link/sim-gateway.toml
```

<div dir="rtl">

לחזרה לשער האמיתי: `m17gw rollback --start`.

</div>
