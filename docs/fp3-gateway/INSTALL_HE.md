<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# מעבר ל-FP3 על oldsdr (Raspberry Pi 5, Debian 13)

המדריך מעביר את השער הקיים (`~/m17link/vehicle-gateway`, קליטה בלבד עם RSP1B) לגרסת FP3, **ליד** הקיים. התיקייה הקיימת, `~/m17link/rsp1b-gateway.toml`, הנתונים ב-`~/m17link/gateway-data-rsp1b`, הטוקנים והשירות `m17link-rsp1b-rx.service` אינם נמחקים ואינם נערכים. Tailscale Serve ממשיך להפנות ל-`127.0.0.1:8480` ולא משנים בו דבר.

**מה נבדק ומה לא.** כל הרצף (אבחון, גיבוי, בנייה, התקנה, מעבר, חזרה, מעבר בין פרופילים) הורץ בהצלחה במחשב x86_64 עם Python 3.13, ‏Node 20.19.2 ו-npm 9.2.0, עם systemd מדומה ו-IQ סינתטי. **לא הורץ על Pi, לא על aarch64, לא עם RSP1B אמיתי ולא עם רדיו.** לכל חבילות ה-Python יש גרסה מוכנה ל-aarch64.

**בכל המדריך השידור כבוי** (`tx_enabled = false`). אין להפעיל שידור לפי המדריך הזה.

מריצים כמשתמש הרגיל, בלי `sudo`, חוץ מהמקומות שבהם הוא כתוב.

## 1. הקוד, בתיקייה חדשה

מתקינים את ה-commit שבעל האינטגרציה מכריז עליו ב-`integration/field-preview-3`, ושה-CI שלו ירוק. את המזהה שלו כותבים במקום `COMMIT`:

</div>

```bash
cd ~/m17link && git clone https://github.com/Shahar373/DM32-M17-Link.git src-fp3
git -C ~/m17link/src-fp3 checkout --detach COMMIT
alias m17gw=~/m17link/src-fp3/gateway/deployment/oldsdr/m17gw
```

<div dir="rtl">

הקיצור `m17gw` קיים רק בחלון הנוכחי. בחלון חדש מריצים שוב את השורה האחרונה.

## 2. אבחון: פקודה אחת, קריאה בלבד

</div>

```bash
python3 ~/m17link/src-fp3/docs/fp3-gateway/deploy/m17diag | tee ~/m17link/diag-before.txt
```

<div dir="rtl">

אם הקובץ עדיין לא נמצא ב-commit שהותקן:

</div>

```bash
git -C ~/m17link/src-fp3 show origin/integration/fp3-gateway:docs/fp3-gateway/deploy/m17diag > ~/m17link/m17diag && python3 ~/m17link/m17diag | tee ~/m17link/diag-before.txt
```

<div dir="rtl">

הפקודה לא משנה דבר, לא פותחת פורט, רדיו או מקלט, ולא מדפיסה תוכן של טוקן. **לפני שממשיכים, בדקו בפלט:**

| מה | מה צריך להופיע | אם לא |
|---|---|---|
| `present:` | `changed tracked files: 0` | יש בתיקייה הקיימת שינויים מקומיים. אל תיגעו בהם, ודווחו |
| `m17link-rsp1b-rx.service` | `active`, ונתיבי `WorkingDirectory` ו-`ExecStart` | אם השם או הנתיב שונים, עצרו ודווחו |
| `database:` | `ok, schema 7` | אם schema נמוך מ-7: החזרה לגרסה הישנה תצריך `--database` (סעיף 12). אם לא `ok`: עצרו |
| `tailscale serve status` | הפניה ל-`127.0.0.1:8480` | לא משנים כאן כלום; דווחו |
| `SoapySDR` | אם הוא נמצא ב-`.venv` הקיים אבל `preflight` כותב שהוא חסר | עצרו ודווחו. הגרסה החדשה משתמשת ב-SoapySDR של המערכת |
| `ModemManager` | `inactive` | לפני חיבור ה-DM32 (סעיף 7) צריך לטפל בזה |

הפלט מכיל אותות קריאה, נתיבים ואת שם ה-Tailscale שלכם. קראו אותו לפני שמשתפים.

## 3. גיבוי

עותק עקבי של מסד הנתונים, ההגדרות ויחידות השירות (השער ממשיך לרוץ):

</div>

```bash
m17gw backup --profile rsp1b
```

<div dir="rtl">

ועותק של כל תיקיית הנתונים (הקלטות, מפות, אסימוני הכניסה לאתר) ושל השירות, שרק אתם יכולים לקרוא:

</div>

```bash
(umask 077; tar -C ~/m17link -czf ~/m17link/before-fp3-files.tar.gz rsp1b-gateway.toml gateway-data-rsp1b -C ~ .config/systemd/user/m17link-rsp1b-rx.service)
tar -tzf ~/m17link/before-fp3-files.tar.gz | head
git -C ~/m17link/vehicle-gateway rev-parse HEAD > ~/m17link/before-fp3-commit.txt
```

<div dir="rtl">

קובצי הטוקן של טלגרם נשארים במקומם ואינם מועתקים. אם `tar` מזהיר שקובץ השתנה בזמן הקריאה, זה מסד הנתונים; העותק העקבי שלו הוא זה של `m17gw backup`. רצוי להעתיק את שני הגיבויים גם למחשב אחר.

## 4. תלויות, בנייה ובדיקת האתר

</div>

```bash
m17gw preflight
```

<div dir="rtl">

מתקינים רק את מה שמסומן כחסר:

</div>

```bash
sudo apt install git cmake build-essential python3-venv ffmpeg libcodec2-1.2 libopus0 python3-soapysdr
```

<div dir="rtl">

את Node ואת npm שכבר מותקנים (20.19.2 ו-9.2.0) לא משדרגים. בונים (צריך אינטרנט):

</div>

```bash
m17gw build --out ~/m17link
cd ~/m17link && sha256sum -c m17link-vgw-*.tar.gz.sha256
```

<div dir="rtl">

הצלחה: נוצר `m17link-vgw-0.1.0-XXXXXXX.tar.gz` והבדיקה כותבת `OK`. אזהרת `EBADENGINE` או שגיאה: עצרו.

## 5. התקנה ליד הקיים, ותאימות ההגדרות

</div>

```bash
m17gw install ~/m17link/m17link-vgw-0.1.0-XXXXXXX.tar.gz
```

<div dir="rtl">

נוצרת סביבת Python נפרדת בתוך `~/m17link/releases/NAME/venv`, נבנית הספרייה של M17, והשער הרץ לא נוגעים בו. `NAME` הוא השם שמודפס בסוף.

עכשיו בודקים שהגרסה החדשה מקבלת את **ההגדרות הקיימות** כמות שהן:

</div>

```bash
R=~/m17link/releases/NAME
M17LINK_VGW_VENDOR=$R/vendor M17LINK_LIB=$R/lib/libm17link.so $R/venv/bin/python -m m17link_vgw check-config --config ~/m17link/rsp1b-gateway.toml > /dev/null
```

<div dir="rtl">

הצלחה: `OK` (ייתכנו שורות `WARNING`). `INVALID`: עצרו ודווחו את השורה. **אין צורך בהמרה:** אותו קובץ, אותה תיקיית נתונים, אותו מסד נתונים (schema 7), אותם אסימוני כניסה.

> אל תוסיפו `[hddata]` או `[hdlive]` ל-`rsp1b-gateway.toml` כל עוד השירות הישן הוא דרך החזרה: הגרסה הישנה לא תעלה עם חלק שהיא לא מכירה.

## 6. מעבר לגרסה החדשה, קליטה בלבד עם ה-RSP1B

</div>

```bash
m17gw preflight --profile rsp1b
m17gw activate NAME --profile rsp1b --start
m17gw status
```

<div dir="rtl">

לפני המעבר נוצר גיבוי נוסף. אם הגרסה החדשה לא עונה תוך 40 שניות, הכלי חוזר לבד לקודמת. עברו על [סעיף 10](#10) באתר, באותה כתובת כמו תמיד.

אחרי הפעלה מחדש עדיין יעלה השירות **הישן**. רק כשאתם מרוצים:

</div>

```bash
systemctl --user disable m17link-rsp1b-rx.service && systemctl --user enable m17link-gateway@rsp1b.service
sudo loginctl enable-linger $USER
```

<div dir="rtl">

## 7. ה-DM32 השני, בכבל USB

> **זהירות.** קו הנתונים של הכבל הוא גם קו השידור. לפני החיבור: עומס דמה על הרדיו, הספק נמוך, ויד על התקע. אם הרדיו משדר כשלא ביקשתם, שלפו את הכבל.

**לפני הכול, קושחה.** רדיו עם קושחת היצרן לא מדבר עם השער. צריך קושחת M17Link. התקנתה היא לפי [ערכת ההתקנה](../fp3-kit/INSTALL_HE.md) בלבד, ורק אחרי שהגרסה אושרה שם. קודם מגבים את הרדיו ([BACKUP_RADIO_B_HE.md](../fp3-kit/BACKUP_RADIO_B_HE.md)). שתי אזהרות של צוות הקושחה:

- לא כותבים הגדרות ולא CPS באף תמונה לפני שעבר שלב 1.5 ב-[תוכנית שני הרדיואים](../fp3/TWO_RADIO_PLAN.md). בתמונה לקליטה בלבד (`hd-lab`) חסרים תיקוני האחסון (K17 ב-[RISKS.md](../fp3/RISKS.md)).
- רדיו שהגיע עם קושחת היצרן עלול לא לשמור שום הגדרה, כולל TX inhibit (K18). אל תסמכו על TX inhibit שמור; השתמשו בעומס דמה.

רדיו עם FP2.x מספיק ל-M17 רגיל (בלי HD), אבל עצירה מהשער לא מושכת ממנו בחזרה הודעה שכבר קיבל.

**החיבור.** ברדיו: אות קריאה `SHAHARG1`, ערוץ 431.850 MHz ו-CAN כמו ב-SHAHAR-1. השער לא מכוון את הרדיו ולא יודע אם החליפו בו ערוץ. אחר כך:

</div>

```bash
m17gw serial
```

<div dir="rtl">

הצלחה: מתאם CH340 אחד ושורת `port = "/dev/serial/by-id/..."`. אין הרשאה: `sudo usermod -aG dialout $USER`, ואז התנתקות והתחברות. אין מתאם בכלל: בדקו `dmesg`; אם `brltty` מותקן, הוא עלול לתפוס את ה-CH340.

קובץ הגדרות לרדיו לבדו:

</div>

```bash
m17gw config dm32
```

<div dir="rtl">

ערכו את `~/m17link/dm32-gateway.toml`:

1. `port` – השורה מלמעלה.
2. העתיקו מ-`rsp1b-gateway.toml` את `[telegram]` (כולל ה-routes), ואת `[server]`, `[location]`, `[maps]` אם שיניתם בהם משהו. מעתיקים נתיבים לקובצי טוקן, לא את הטוקן עצמו.
3. השאירו `tx_enabled = false`, ‏`voice_tx = false`, ואת `[hddata]` ו-`[hdlive]` כבויים.

</div>

```bash
m17gw preflight --profile dm32
m17gw activate NAME --profile dm32 --start
```

<div dir="rtl">

בדיקה: **הרדיו לא משדר** בהפעלה, בעצירה ובניתוק הכבל. בעמוד **רדיו** מופיעים `SHAHARG1` וגרסת הקושחה. טקסט מ-SHAHAR-1 מופיע פעם אחת. זה שלב B ב-[רשימת הקבלה](HARDWARE_ACCEPTANCE.md).

## 8. הגדרות שכדאי להכיר

| רוצים | משנים |
|---|---|
| הקלטת שיחות M17 מה-DM32 | `voice_rx = true` תחת `[radio.dm32]`, אחרי שטקסט עובד |
| לשמוע שיחות HD LIVE | ספריית IMBE שבניתם בעצמכם. היא אינה מסופקת, מסיבות רישוי. בקובץ `~/m17link/gateway.env`: `M17LINK_HD_MBE=/path/to/library.so`. בלעדיה השיחות נשמרות ואי אפשר לנגן אותן |
| קבצי HD DATA בטלגרם | `telegram = true` תחת `[hddata]`, ו-`forward_files = true` ב-route |
| סיכום סוללה בטלגרם | `forward_telemetry = true` ב-route. אין בו מיקום |
| שצ'אט יכתוב רק לתחנות מסוימות | `send_stations = ["SHAHAR-1"]` ב-route |

> **טלגרם עם DM32 מסנן אחרת מ-RSP1B.** `allowed_sources` של `[radio.rsp1b]` לא חל על מה שה-DM32 קולט. שם קובעים `[field] station` ושדה `stations` ב-route. וגם `telegram_sources = []` לא חוסם מיקומים ב-DM32: אם מפעילים שיתוף מיקום, כתבו בו את שמות התחנות.

## 9. מעבר בין המקלטים, ושניהם יחד

**כן, ה-DM32 וה-RSP1B יכולים לעבוד בו זמנית**, בפרופיל `dual`: תהליך אחד, ה-DM32 הוא הרדיו, וה-RSP1B מקלט שני לקליטה בלבד. הודעה ששניהם שמעו נשמרת פעם אחת. **לא** מריצים שני שירותי שער במקביל: הם חולקים פורט ומסד נתונים, והפעלת אחד עוצרת את האחרים.

| פרופיל | מה פעיל | קובץ |
|---|---|---|
| `rsp1b` | RSP1B, קליטה בלבד | `rsp1b-gateway.toml` |
| `dm32` | DM32 בלבד | `dm32-gateway.toml` |
| `dual` | DM32 + RSP1B | `dual-gateway.toml` |

</div>

```bash
m17gw config dual
```

<div dir="rtl">

ערכו כמו בסעיף 7, והעתיקו גם את `[radio.rsp1b]` מקובץ ה-RSP1B (`rx_args`, הגבר, `allowed_sources`). מעבר בין פרופילים, לכל כיוון:

</div>

```bash
m17gw activate NAME --profile dual --start
m17gw activate NAME --profile rsp1b --start
```

<div dir="rtl">

הנתונים משותפים, והודעות שחיכו נעצרות (held) עד שתשחררו. אם הפעלתם עלייה אוטומטית, העבירו אותה לפרופיל שבחרתם (`disable` לקודם, `enable` לחדש).

**להשאיל את ה-RSP1B לתוכנה אחרת:** ב-`rsp1b`: ‏`m17gw sdr release` ואחר כך `m17gw sdr reclaim`. ב-`dual`: באתר, **רדיו** ← כרטיס המקלטים; ה-DM32 ממשיך לעבוד.

> ה-RSP1B ליד DM32 **משדר** לא נמדד, ומשדר חזק קרוב עלול להזיק לכניסה שלו. כל עוד השידור כבוי זה לא קורה.

<a id="10"></a>

## 10. בדיקות אחרי כל מעבר

| בדיקה | איך | הצלחה |
|---|---|---|
| נתונים קיימים | עמודי הודעות, תחנות, מפה, קול | ההיסטוריה וההקלטות במקומן, והכניסה לאתר באותו אסימון |
| Tailscale | מהטלפון, באותה כתובת | האתר נפתח בעברית |
| טקסט | SHAHAR-1 שולח בעברית | פעם אחת באתר, בדיוק אותו טקסט |
| טלגרם | אותו טקסט, ו-`/status` לבוט | פעם אחת בצ'אט. רק שער אחד יכול להשתמש בבוט בו זמנית |
| מפה | דוח מיקום מ-SHAHAR-1 | התחנה במקום הנכון, עם שעה עדכנית |
| טלמטריה | דוח DT1 | מופיע בעמוד טלמטריה |
| קול | שיחה של 10 שניות | הקלטה אחת שלמה ונשמעת (ב-DM32 רק עם `voice_rx`) |
| DATA ONLY | פתחו את העמוד | כתוב שזה שלב סימולציה ואין תעבורה לרדיו. **זה התקין: אין מה לבדוק באוויר** |
| שידור | עמוד רדיו | כבוי; אין אפשרות לאשר שידור |
| יציבות | 24 שעות | בלי אתחולים, זיכרון יציב, מתחת ל-75 מעלות |

## 11. HD LIVE ו-HD DATA: מה נתמך

**שום נתיב HD לא נבדק על רדיו או RSP1B אמיתי.** "כן" פירושו: קיים בתוכנה ונבדק בסימולציה או ב-IQ סינתטי.

| נתיב | HD DATA קליטה | HD DATA שידור | HD LIVE קליטה | HD LIVE שידור |
|---|---|---|---|---|
| RSP1B לבדו | כן | **לא** (גם לא אישור קבלה) | כן | **לא** |
| DM32 עם FP2 / FP2.1 | לא | לא | לא | לא |
| DM32 עם `m17link-fp3-hd-lab` | כן | לא | לא | לא |
| DM32 עם `m17link-fp3-full` | כן | כן, כבוי כברירת מחדל | כן | כן, כבוי כברירת מחדל |
| `dual` | דרך ה-DM32 לפי הקושחה; ה-RSP1B משלים מה שה-DM32 החמיץ | דרך ה-DM32 בלבד | DM32 לפי הקושחה, וגם RSP1B | דרך ה-DM32 בלבד |
| סימולטור | מדומה | מדומה | מדומה | מדומה |

**איך מפעילים קליטה** (רק אחרי שהשירות הישן כבר אינו דרך החזרה, ורק ב-`rsp1b-gateway.toml`): `hd_data = true` ו/או `hd_live = true` (דורש `voice_record = true`) תחת `[radio.rsp1b]`, ול-HD DATA גם `[hddata] enabled = true` ו-`source = "rsp1b"`. ב-`dm32`/`dual`: ‏`[hddata] enabled = true`, ‏`source = "dm32"`, ו-`[hdlive] enabled = true`. הרדיו עצמו צריך להיות במצב HD DATA או HD LIVE; השער לא יכול להחליף אותו.

**שידור HD** דורש `tx_enabled`, ‏`transmit`, ‏`real_transmit`, אישור מנהל באתר ו-Host TX ברדיו. **לא מפעילים אותו לפי המדריך הזה.** הסקירה העצמאית מתירה אותו רק לעומס דמה, אחרי הכול.

**לא נתמך בכלל:** `source = "rsp1b"` בפרופילי `dm32`/`dual`; ‏HD DATA לכולם (@ALL); דיבור חי ב-M17 רגיל דרך רדיו אמיתי; הפצת ה-IMBE; החלפת IMBE ב-Codec 2; ‏DATA ONLY דרך רדיו; HD דרך הכבל ב-Studio.

## 12. חזרה לאחור

**צעד אחד אחורה** (לפני ה-`activate` האחרון):

</div>

```bash
m17gw rollback --start
```

<div dir="rtl">

**חזרה לשער המקורי, מכל מצב** (זו הדרך הבטוחה):

</div>

```bash
systemctl --user stop 'm17link-gateway@*'
systemctl --user disable m17link-gateway@rsp1b.service m17link-gateway@dm32.service m17link-gateway@dual.service
systemctl --user enable --now m17link-rsp1b-rx.service
```

<div dir="rtl">

הנתונים נשארים, כולל מה שהתקבל ב-FP3. אם הגרסה הישנה כותבת שמסד הנתונים חדש מדי, או שהנתונים נפגמו: עוצרים הכול, ומחזירים את העותק מסעיף 3. התיקייה הנוכחית נשמרת בצד:

</div>

```bash
mv ~/m17link/gateway-data-rsp1b ~/m17link/gateway-data-rsp1b.aside
tar -C ~/m17link -xzf ~/m17link/before-fp3-files.tar.gz gateway-data-rsp1b
cp ~/m17link/backups/TIMESTAMP-manual/gateway.sqlite3 ~/m17link/gateway-data-rsp1b/gateway.sqlite3
rm -f ~/m17link/gateway-data-rsp1b/gateway.sqlite3-wal ~/m17link/gateway-data-rsp1b/gateway.sqlite3-shm
```

<div dir="rtl">

`TIMESTAMP-manual` הוא שם התיקייה ש-`m17gw backup` הדפיס.

**תקלה ידועה ב-`m17gw`:** אחרי `rollback` בין פרופילים, `status` עלול לכתוב את שם הפרופיל שעזבתם. השורה `running:` היא הנכונה. הוסיפו `--profile` ל-`backup` אחרי rollback.

## 13. כשמשהו לא עובד

</div>

```bash
python3 ~/m17link/src-fp3/docs/fp3-gateway/deploy/m17diag | tee ~/m17link/diag-after.txt
m17gw logs
```

<div dir="rtl">

`preflight` בודק את **כל** קובצי ההגדרות. כשה-DM32 מנותק, `FAIL  radio cable ... not there` תחת `dm32-` או `dual-gateway.toml` הוא צפוי ואינו מפריע לפרופיל `rsp1b`.

`logs` שומר תיקייה עם היומן ועם תוצאת הבדיקה. קראו לפני שמשתפים.

**להכיר את האתר בלי רדיו:** `m17gw config sim` ואז `m17gw activate NAME --profile sim --start`. הנתונים בתיקייה נפרדת. כניסה דורשת אסימון:

</div>

```bash
cd ~/m17link/gateway-current && M17LINK_VGW_VENDOR=$PWD/vendor M17LINK_LIB=$PWD/lib/libm17link.so venv/bin/python -m m17link_vgw token create me --role admin --config ~/m17link/sim-gateway.toml
```

<div dir="rtl">

לחזרה: `m17gw activate NAME --profile rsp1b --start`.

</div>
