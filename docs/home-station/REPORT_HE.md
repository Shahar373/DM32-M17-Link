<div dir="rtl">

# דוח סיום – שלב 14A: תחנת בית על Raspberry Pi

ענף: `claude/tender-lovelace-jo518r` (מבוסס על `5be7a85`). לא בוצע מיזוג ל-main.

## 1. תקציר מנהלים

נבנתה **M17Link Home Station**: מערכת לתחנת בית על Raspberry Pi 5 שקולטת הודעות M17 ומציגה אותן בלוח בקרה מקומי, בלי מחשב Windows. יש שני פרופילים:

* **פרופיל A (ברירת מחדל): קליטה בלבד.** SDRplay RSP1A/RSP1B דרך מקלט ה-SDR הקיים (`sdr/m17link_sdr`), עם העברה אופציונלית לטלגרם דרך הגשר הקיים של המקלט.
* **פרופיל B: שער.** קורא את ה-M17Link Gateway הקיים עם טוקן **צופה (viewer)** בלבד.

התחנה **אינה משדרת**, אין בה נתיב קוד לשידור, והיא לעולם לא משחזרת הרשאת שידור אחרי אתחול.

מה הושלם:

* קוד פעיל: מאגר הודעות, קליטה מדויקת פעם אחת, מפקח רכיבים, לוח בקרה עם 11 עמודים (אנגלית ועברית מימין לשמאל, ערכת כהה ובהירה), יחידות systemd, סקריפטי התקנה ושדרוג עם חזרה לאחור אוטומטית, גיבויים, אבחון והדגמה במצב לא מקוון בפקודה אחת.
* 136 בדיקות שעוברות ב-Python 3.11 וב-3.12, וכיסוי קוד של 72%.
* מדידות ביצועים וריצת soak של 60 דקות.

**חשוב:** הכול נבדק על **x86-64 בתוך קונטיינר**. לא היה Raspberry Pi, לא היה מקלט SDR, לא היה DM32, ולא היה טלגרם אמיתי.

## 2. ארכיטקטורה

שני תהליכים נפרדים, שחולקים רק קבצים:

* **`m17link-home-receiver.service`: תהליך המקלט.**
  * נועל את ההתקן (`flock` ב-`/run/m17link`).
  * מריץ את `make_source` ואת `ReceiverRun` הקיימים, כולל מפענח M17.
  * כותב יומן session (`SessionLog`) וקובץ heartbeat.
  * מעביר לטלגרם דרך `Bridge` הקיים.
* **`m17link-home.service`: התחנה.**
  * קוראת את יומני ה-session. ההיסט נשמר באותה טרנזקציה כמו הרשומות, ולכן כל הודעה נכנסת בדיוק פעם אחת.
  * SQLite במצב WAL, עם הגירות סכמה. סכמה חדשה מהמוכר נדחית.
  * מפקח רכיבים עם backoff.
  * ניטור מערכת ודיסק.
  * FastAPI ו-WebSocket.
  * רצה עם `PrivateDevices=yes`, כך שאינה יכולה לפתוח התקן USB או סריאלי.

קריסה של המקלט אינה מפילה את לוח הבקרה. ההודעות של session שנקטע מסומנות `interrupted`, ולא נשלחות שוב אוטומטית.

מצבי העברה:

`not_configured / filtered / pending → retrying → uncertain → forwarded | failed | interrupted`

לכל מצב יש דירוג, כך שהמצב לעולם אינו חוזר אחורה. פירוט: `docs/home-station/ARCHITECTURE.md`.

## 3. רכיבים קיימים שנעשה בהם שימוש חוזר

| צורך | רכיב קיים |
|---|---|
| מקור IQ | `m17link_sdr.runner.make_source` |
| פענוח M17 | `m17link_sdr.runner.ReceiverRun` + `libm17link` |
| העברה לטלגרם, רשימת היתרים, LIVE בלבד | `m17link_sdr.bridge.Bridge`, `m17link_sdr.telegram` |
| יומן session | `m17link_sdr.session.SessionLog` |
| טלגרם מדומה | `MockBotApi` |
| פרופיל B | ה-Gateway דרך REST עם טוקן צופה |
| אירועים, הגבלת גוף בקשה, הגבלת קצב, sd_notify, ניטור | `EventBus`, `BodyLimit`, `Limiter`, `sdnotify`, `Monitor` מה-gateway |
| שער מדומה לבדיקות | `tools/gateway_stress.py` (`Live`) |

לא שוכפלו מפענח, פרוטוקול טלגרם או נתב. לא שונה אף קובץ בתיקיות `gateway/`, `sdr/`, `firmware/`, `station_map/`, ב-Studio, ב-workflows או במסמכי השורש.

## 4. יכולות שמומשו

* **מרכז הודעות (קריאה בלבד):**
  * חיפוש וסינון לפי מצב העברה, תווית ותחנה;
  * תצוגה לפי שיחה;
  * הסתרת כפילויות;
  * ייצוא CSV או JSON אחרי אישור, למנהל בלבד;
  * מדיניות שמירה, שבה מועדפים לעולם אינם נמחקים;
  * מצבי העברה מובחנים ומוסברים. למשל `uncertain` מוצג כ"ייתכן שתופיע פעמיים".
* **ספריית תחנות:**
  * מועדפים, כינויים והערות;
  * ייבוא וייצוא;
  * מקום שמור ומושבת ל-`m17link.location.v1`.
* **טלגרם:** תצוגת ניטור בלבד. התחנה אינה שולחת בעצמה. כל הפיתוח נעשה עם mock בלבד.
* **אמינות:**
  * מפקח רכיבים עם backoff;
  * watchdog של systemd;
  * עבודה בלי מקלט וחיבור מחדש אחרי ניתוק;
  * טעינת תצורה בטוחה ב-SIGHUP;
  * מצב קריאה בלבד כשהדיסק מלא;
  * תורים חסומים בגודל לכל לקוח WebSocket;
  * בדיקת שלמות מסד הנתונים.
* **לוח בקרה:** Overview, Messages, Receiver, Stations, Telegram, System health, Diagnostics, Logs, Backups, Settings, About. עדכונים חיים, ללא CDN.
* **כלים:**
  * install, upgrade, rollback, uninstall, backup, restore, preflight, diagnostics, release;
  * גילוי חומרה לקריאה בלבד (`m17link-home discover`);
  * מקלט מדומה;
  * `perf.py`;
  * `soak_24h.sh`.

## 5. חומרה נתמכת

* **SDRplay** (vendor `1df7`): RSP1A `3000`, RSP1B `3050`, וגם RSP1, RSP2, RSPduo, RSPdx ו-RSPdxR2 בזיהוי.
* מנהלי התקן, לבחירת המפעיל:
  * **SDRconnect headless 1.0.12 ARM64** (מומלץ). פורט ברירת המחדל בלינוקס לא אומת; בדוגמה הרשמית הוא 5454.
  * **SDRplay API 3.15.2 + SoapySDRPlay3**. SoapySDRPlay3 לא נארז בהפצות, ויש לבנות אותו מקוד.
* ספריות SDRplay **אינן מופצות** במאגר: הרישיון אוסר הפצה.
* **ADALM-Pluto** (`0456:b673`): אופציונלי, לא נבדק. אין צורך לשנות קושחה ל-70 ס"מ.
* **DM32**: רק דרך ה-gateway הקיים.

פירוט: `HARDWARE_SUPPORT.md`.

## 6. מוכנות ל-Raspberry Pi

| רמה | מצב |
|---|---|
| ריצה על x86-64 | ✔ כל הבדיקות, ההדגמה, הביצועים וה-soak |
| זמינות תלויות ל-ARM64 | ✔ נבדק מאינדקסי חבילות: יש wheels ל-aarch64 של fastapi, uvicorn, pydantic ו-numpy; ‏SoapySDR 0.8.1 ארוז ל-arm64; ‏SDRplay API ו-SDRconnect מספקים arm64 |
| בנייה צולבת ל-ARM64 | ✘ לא בוצעה (הספרייה הנייטיבית נבנית על ה-Pi עצמו) |
| אמולציית ARM | ✘ לא בוצעה |
| Pi פיזי | ✘ **לא נבדק** |

על Pi 5: ספק כוח של 5V/5A נחוץ כדי לקבל זרם USB מלא; בלעדיו המגבלה היא 600mA. מומלץ גם קירור אקטיבי ו-SSD.

## 7. נוהל פריסה

1. מתקינים חבילות מערכת (`python3-venv`, `cmake`, `build-essential`).
2. מריצים `install.sh --dry-run`, ואז `sudo tools/home_station/install.sh`.
3. עורכים את `/etc/m17link-home/home.toml` ואת `sdr_rx.toml`. טלגרם כבוי כברירת מחדל ורשימת ההיתרים ריקה.
4. מריצים `check-config` ו-`preflight.sh`.
5. מפעילים: `systemctl enable --now m17link-home-receiver m17link-home m17link-home-backup.timer`.
6. יוצרים טוקן מנהל: `m17link-home token create NAME admin`. אין משתמש ברירת מחדל ואין סיסמת ברירת מחדל.
7. ניגשים ללוח מ-`127.0.0.1:8020`, דרך מנהרת SSH או דרך Tailscale Serve. אין לפתוח פורטים בנתב.

שדרוג: `upgrade.sh` לוקח גיבוי, בודק את התצורה ואת הבריאות, וחוזר לאחור אוטומטית אם משהו נכשל. הסרה: `uninstall.sh` שומר נתונים, אלא אם מבקשים במפורש `--purge-data --yes-delete-my-data`. פירוט: `RASPBERRY_PI_INSTALL.md`.

## 8. הדגמה לא מקוונת

```bash
PYTHONPATH=home_station:gateway:sdr:host/sdk/python:tools python3 -m m17link_home demo
```

ההדגמה מריצה מקלט מדומה עם `SessionLog`, `Bridge` ו-`MockBotApi` האמיתיים. כל הנתונים מסומנים SIMULATED, ויש באנר בכל עמוד. ההדגמה לא פותחת חומרה, פורט סריאלי או חיבור רשת. זה נבדק אוטומטית: אין קבצי `/dev` פתוחים ואין חיבורים שאינם loopback.

תרחיש ההדגמה כולל: ניתוק מקלט וחיבור מחדש, השבתת טלגרם, timeout, פרץ הודעות, קריסה וכשל רכיב.

## 9. צילומי מסך

27 צילומים ב-deviceScaleFactor 2, עם גלריה לא מקוונת: `docs/development/ui-previews/home-station/index.html`. הצילומים כוללים:

* כל 11 העמודים באנגלית ובערכה כהה;
* עברית מימין לשמאל;
* ערכה בהירה;
* נייד (אמולציית Pixel 7), באנגלית ובעברית;
* מצב תקלה (מקלט מנותק וטלגרם מושבת);
* מצב התאוששות;
* מסך כניסה.

כל הצילומים הם מנתוני הדגמה מדומים.

## 10. תוצאות ביצועים

כל המדידות נעשו על x86-64 (4 ליבות, 16GB), **לא על Raspberry Pi**. כל תהליך נמדד בנפרד דרך `/proc`. התוצאות הגולמיות נמצאות ב-`docs/home-station/perf-results/`.

| תרחיש | תוצאה |
|---|---|
| הפעלה | ה-API מוכן אחרי 0.54 שניות; ההודעה הראשונה נקלטת אחרי 1.29 שניות |
| עומס API (‏60 שניות) | 2,996 בקשות, 0 שגיאות; p50 ‏8.7ms, ‏p95 ‏13.8ms |
| 20 לקוחות WebSocket | 5,500 אירועים, 0 resync, 0 שגיאות |
| 10 לקוחות איטיים | הלקוחות האחרים לא הושפעו; התורים נשארו בגבולות |
| פרץ הודעות | **20,000 הודעות ב-12 שניות** (1,669 בשנייה), כולן נקלטו |
| מסד של 200,000 הודעות (80MB) | הפעלה ב-0.41 שניות; רשימת הודעות ב-5ms; חיפוש טקסט ב-72ms; תצוגת שיחות ב-361ms; גיבוי ב-4.5 שניות |
| הריגת המקלט (SIGKILL ×3) | הלוח זיהה בתוך כ-10 שניות; הקליטה חזרה בתוך כ-12 שניות; **0 כפילויות** |
| השבתת טלגרם | תור של עד 190 הודעות התרוקן במלואו אחרי החזרה; 0 גלישות תור |
| פרופיל B | כל הודעות השער נקלטו; p95 ‏4.4ms |
| soak של 60 דקות (קוד סופי) | 3,195 הודעות; 3,600 בקשות API עם 0 שגיאות; 65,404 אירועי WebSocket; 0 resync; 0 כפילויות; שלמות המסד תקינה; 3 הריגות של המקלט ו-2 גיבויים בזמן עומס |

## 11. חקירת זיכרון

* **ריצה 1 (‏60 דקות):** הזיכרון של המקלט (RSS) טיפס בכל מחזור חיים של התהליך עד ל**רמה של כ-297MB**, קרוב למגבלת `MemoryHigh=300M`.
* **בדיקה בתוך התהליך** (`tools/home_station/mem_probe.py`, עם `tracemalloc`), על נתיב הקליטה הקיים `make_source` + `ReceiverRun`, לאורך 17,000 בלוקים ו-136 sessions:
  * הזיכרון של Python נשאר **קבוע**: 14.4MB בהתחלה, 14.5MB בסוף.
  * `malloc_trim(0)` הוריד את ה-RSS **מ-172MB ל-68MB**.
  * `MALLOC_ARENA_MAX=2` לא שינה דבר.

  **מסקנה: אין דליפה.** glibc שומר זיכרון שמערכים זמניים גדולים של numpy שחררו.
* **התיקון,** בקוד של התחנה בלבד, בלי לשנות את `sdr/`: המקלט קורא ל-`malloc_trim(0)` כל 60 שניות ובסוף כל session.
* **ריצה 2 (‏60 דקות, קוד סופי):**

| | ריצה 1 (בלי trim) | ריצה 2 (עם trim) |
|---|---|---|
| מינימום RSS בחלון של 5 דקות | 87–297MB; פעמיים תקוע על 297 | 54–104MB |
| חציון | כ-210–297MB | 130–202MB |
| מקסימום | 297MB | 234–272MB, והתבנית חוזרת בכל מחזור חיים בלי מגמת עלייה |

* **התחנה:** עלתה מ-52.8 ל-60.7MB, והייתה יציבה ב-20 הדקות האחרונות (60.52 עד 60.72MB). 8 threads ו-14–16 file descriptors לאורך כל הריצה.
* **מה כן ומה לא נטען:** לא נמדדה הצטברות אחרי חימום, ב-60 דקות על x86. **אין טענה שזה תקף ל-24 שעות או ל-Pi.** לשם כך יש `soak_24h.sh`.

נשארו שיאים זמניים של עד 272MB בין קריאות ה-trim. חלקם נובע מהמקור הסינתטי, שמייצר סצנה חדשה בכל session קצר.

## 12. החלטות אבטחה

* **רשת:** האזנה ל-`127.0.0.1` בלבד כברירת מחדל. `0.0.0.0` נדחה. כתובת LAN או VPN מתקבלת רק עם `allow_private_bind`. אין פתיחת פורטים, אין UPnP ואין Funnel.
* **טוקנים:**
  * תפקידים `admin` ו-`viewer`;
  * פורמט `m17hs_` עם hash מסוג PBKDF2 (120,000 איטרציות);
  * תפוגה: 7 ימים כברירת מחדל, 90 ימים לכל היותר;
  * ביטול מיידי, שסוגר גם WebSocket פתוח בתוך כ-5 שניות. זה תוקן בשלב זה ויש לו בדיקה.
* **הגנות דפדפן:**
  * רשימת Host מותרים נגד DNS rebinding;
  * בדיקת Origin;
  * CSRF לא רלוונטי כי אין cookies;
  * CSP מחמיר, בלי inline;
  * הגבלת גודל גוף בקשה ומגבלות קצב;
  * הזדהות WebSocket בהודעה הראשונה.
* **סודות:**
  * נשמרים בקבצים של המפעיל, בבעלות `m17link` עם הרשאות 0600;
  * לעולם לא נשמרים במסד, ביומנים, באבחון או בגיבוי;
  * השמטה (redaction) נעשית בכמה שכבות.
* **רדיו:** הרשאות ניהול נפרדות לגמרי מהרשאת שידור. בפרופיל B התחנה מסרבת לעבוד עם טוקן operator או admin.

פירוט: `SECURITY.md`, `TAILSCALE.md`.

## 13. בדיקות גיבוי ושחזור

נבדקו:

* יצירת גיבוי עם manifest ו-SHA-256;
* אימות;
* רוטציה;
* שחזור, שבו המסד הקודם נשמר בצד.

גיבויים שנבדק שהם נדחים: פגום, קטוע, שעבר שינוי (checksum לא תואם), path traversal, וסכמה חדשה יותר. גם הסקריפטים `backup.sh` ו-`restore.sh` נבדקו בתיקיית staging. השחזור עוצר רק את התחנה, והמקלט ממשיך לקלוט.

הסודות מנוהלים בנפרד מהגיבויים: קבצי התצורה בגיבוי עוברים השמטה. שחזור על Pi אמיתי עוד לא בוצע.

## 14. מגבלות שנותרו

* אין ריצה על Pi, על ARM או עם חומרת SDR או DM32 אמיתית.
* פורט SDRconnect headless לא אומת.
* מצב 600mA של ה-USB לא מזוהה.
* הודעות `interrupted` אינן נשלחות מחדש, וזה מכוון.
* כפילויות בטלגרם אחרי אתחול ה-gateway (IR-1).
* מגבלות הזיכרון ב-systemd מבוססות על מדידות x86.
* יומני session אינם נגזמים אוטומטית.
* הכיסוי של `receiver_worker` נמוך, כי הוא נבדק כתהליך משנה.
* לתהליך המקלט נשארו שיאי זיכרון זמניים של עד 272MB בין קריאות ה-trim, קרוב ל-`MemoryHigh=300M`. יש לעקוב אחרי זה על ה-Pi.

פירוט: `KNOWN_ISSUES.md`.

## 15. בדיקות פיזיות נדרשות

1. התקנה על Pi 5, כולל בניית הספרייה הנייטיבית וה-venv על aarch64.
2. `discover` עם RSP1A ועם RSP1B מחוברים.
3. קליטה אמיתית דרך SDRconnect headless, ובנפרד דרך SoapySDRPlay3.
4. ניתוק וחיבור מחדש של ה-RSP, ואתחול מלא, בלי איבוד ובלי כפילות.
5. בדיקת זרם USB עם ספק 5A ובלעדיו.
6. העברה לטלגרם אמיתי, רק בידי המפעיל, אחרי שנבדקה רשימת ההיתרים.
7. פרופיל B עם DM32 אמיתי.
8. ריצת soak של 24 שעות (`soak_24h.sh --installed`) ושליחת התוצאות.
9. שחזור גיבוי על ה-Pi.
10. Tailscale Serve מטלפון.

## 16. בקשות אינטגרציה

רשימה מדויקת, ללא שינוי ברכיבים האחרים (פירוט ב-`INTEGRATION_REQUESTS.md`):

* **IR-1 (gateway, גבוהה):** אחרי אתחול, שליחת טלגרם שהייתה באמצע חוזרת לתור, ועלולה ליצור כפילות. מבוקש מצב `UNCERTAIN` ושליחה מחדש רק ידנית.
* **IR-2 (gateway):** טוקנים בלי תפוגה.
* **IR-3 (gateway):** אין רשימת Host מותרים.
* **IR-4 (gateway):** דפדוף `before` בלי שובר שוויון לחותמות זמן זהות. התחנה עוקפת זאת עם תוספת של 1ms ודילוג על מזהים שכבר נראו.
* **IR-5 (sdr):** קובץ סטטוס או heartbeat מהמקלט עצמו.
* **IR-6 (sdr):** ‏`SessionLog.abandon()` ציבורי.
* **IR-7 (sdr):** ‏`make_source` לא מעביר את `repeat`.
* **IR-8 (station_map):** ‏`m17link.location.v1`.
* **IR-9:** מוסכמת נעילת התקנים משותפת.

### רשימת תלויות מדויקת

* **זמן ריצה** (`home_station/requirements.txt`):
  * `fastapi>=0.110,<1`
  * `uvicorn>=0.29,<1`
  * `pydantic>=2.5,<3`
  * `pyserial>=3.5,<4`
  * `numpy>=1.24,<3`
* **רכיבי המאגר:** `gateway/` (‏m17link_gateway), `sdr/` (‏m17link_sdr), `host/sdk/python`, והספרייה הנייטיבית `libm17link`, שנבנית עם CMake ו-gcc.
* **מערכת:** Python 3.11 ומעלה, `python3-venv`, `cmake`, `build-essential`, ו-systemd. RestartSteps דורש systemd 254 ומעלה; בגרסאות ישנות יותר המפתח נשמט עם אזהרה.
* **אופציונלי, באחריות המפעיל:**
  * SDRconnect headless 1.0.12, או SDRplay API 3.15.2 + SoapySDRPlay3 0.5.2 + SoapySDR 0.8.1 (`python3-soapysdr`);
  * ל-Pluto: SoapyPlutoSDR ו-libiio;
  * Tailscale.
* **פיתוח ובדיקות:** `pytest`, `pytest-cov`, `httpx`, `websockets`, ו-Playwright/Chromium לצילומים.

## 17. צעדים מומלצים

1. התקנה ראשונה על Pi לפי רשימת הבדיקה ב-`HANDOFF.md`.
2. מימוש IR-1 ב-gateway לפני שמפעילים טלגרם בפרופיל B.
3. ריצת soak של 24 שעות על ה-Pi.
4. החלטה על שליחה ידנית מחדש של הודעות `interrupted`, כפעולה מפורשת של מפעיל.
5. גיזום יומני session.
6. שילוב `m17link.location.v1` אחרי מיזוג Session 2.
7. איסוף כיסוי קוד מתהליכי משנה.

## 18. ענף וקומיטים

ענף `claude/tender-lovelace-jo518r`, מ-`5be7a85`, נדחף ל-origin, ולא מוזג. כל השינויים נמצאים רק בתיקיות `home_station/`, `tests/home_station/`, `tools/home_station/`, `docs/home-station/` ו-`docs/development/ui-previews/home-station/`.

| קומיט | תיאור |
|---|---|
| `83da129` | home station: performance results, memory investigation, memory probe |
| `3f118c4` | home station: receiver worker returns freed memory to the OS; watchdog needs a progressing loop |
| `b48d6d0` | home station: Hebrew report draft (performance sections pending the soak) |
| `3136071` | home station: refresh screenshots after the Telegram page label fix |
| `2ac54f9` | home station: documentation; WebSocket revocation, installer ownership and restore fixes |
| `dba7fb0` | home station: dashboard screenshots and offline gallery (simulated demo data) |
| `136cb1f` | home station: test suite, installer/demo/redaction fixes |
| `4639d34` | home station: systemd units, install/upgrade/rollback/uninstall/backup/restore scripts, perf harness, simulated gateway |
| `5e3fa87` | home station: dashboard frontend (11 pages, en/he RTL, dark/light, live WebSocket) |
| `d86e090` | Home station: package skeleton, config, database, adapters (SDR session log, gateway API, simulated), supervisor, backups, auth, discovery, web API |
| (האחרון) | home station: final soak results, backup naming fix, Hebrew report |

<div dir="ltr">

```bash
git log --oneline 5be7a85..claude/tender-lovelace-jo518r
```

</div>

</div>
