<div dir="rtl">

# ספר הפעלה: התקנת שער הרכב על Raspberry Pi 5 ‏(oldsdr)

זהו המסמך האחד להתקנה על המחשב `oldsdr`: ‏Raspberry Pi 5 עם מערכת Linux קיימת, ‏ADALM-PLUTO Rev.C ומודם LTE ‏ZTE F30 Pro.
הוא מחליף, עבור המחשב הזה, את [INSTALLATION_HE.md](INSTALLATION_HE.md) (שנשאר כהסבר כללי).

> **מה נבדק ומה לא.** כל פקודה כאן נבדקה מול הסקריפטים שבמאגר (ענף `feature/gateway`). ההתקנה כולה, כולל בניית
> החבילה עם אפליקציית הווב, הורצה על מחשב פיתוח x86_64 בתוך תיקיית בדיקה, בלי systemd ובלי Pi
> (`test-dry-run.sh`, ‏HOST). **שום דבר לא הורץ על `oldsdr` ולא על Pluto אמיתי.** ההתקנה הראשונה היא בדיקה. שמרו את
> כל הפלטים בתיקייה `~/m17link-logs` (שלב 0).

**כללי בטיחות לאורך כל המסמך**

- השער מותקן במצב סימולטור, **שידור פיזי כבוי** (`tx_enabled = false`) ו**שיתוף מיקום כבוי**.
- מעבר ל-Pluto במסמך הזה הוא **קליטה בלבד**. אין כאן שום שלב ששולח RF.
- ההתקנה לא משנה הגדרות רשת, לא עוצרת שירותי SDR אחרים ולא מוחקת נתונים.
- טלגרם נשאר במצב `mock` (בלי הודעות אמיתיות) עד שתחליטו אחרת.

הפקודות מוקלדות על ה-Pi, במסוף (SSH או מקלדת), כמשתמש הרגיל שלכם. מקום שבו צריך הרשאות מופיע `sudo`.

---

## שלב 0: תיקייה לפלטים

```bash
mkdir -p ~/m17link-logs
```

## שלב 1: בדיקת מערכת, קריאה בלבד

הפקודות האלה לא משנות דבר.

```bash
hostname; uname -m; cat /etc/os-release | head -4
```

**מצופה:** `oldsdr`, `aarch64`, ‏Debian / Raspberry Pi OS 12 (bookworm) או חדש יותר.

```bash
free -h; df -h / ; vcgencmd get_throttled; vcgencmd measure_temp
```

**מצופה:** לפחות 4GB פנויים בדיסק. `throttled=0x0` (כל ערך אחר: בעיית ספק כוח).

```bash
lsusb
```

**מצופה:** ה-Pluto מופיע כ-`0456:b673 Analog Devices`. מודם ה-ZTE מופיע בשורה משלו.

```bash
ip -br addr; ip route
```

**חשוב:** לשני ההתקנים יש ממשק רשת על USB. השורה `default via ...` חייבת לעבור דרך מודם ה-LTE, **לא** דרך
`192.168.2.x` של ה-Pluto. אם ברירת המחדל עוברת דרך ה-Pluto, עצרו כאן ופתרו זאת ידנית. ההתקנה לא נוגעת ברשת.

```bash
systemctl list-units --type=service --no-pager | grep -Ei "m17|sdr|pluto|iio|soapy|rtl|tailscale"; ss -ltnp | grep -E ":(8017|8480) " || echo "ports 8017/8480 free"
```

**מצופה:** רשימת שירותים קיימים. אם `m17link-gateway.service` (שער Phase 10) קיים, זה בסדר: שני השערים חיים זה לצד זה
(פורט 8017 מול 8480), ורק אחד מהם יכול להחזיק את הרדיו בכל רגע (נעילת התקן משותפת).

## שלב 2: הורדת קוד המקור ובדיקת תלויות

```bash
sudo apt update && sudo apt install -y git
```

```bash
git clone --branch feature/gateway https://github.com/Shahar373/DM32-M17-Link.git ~/m17link-src
```

```bash
cd ~/m17link-src && git log --oneline -1
```

רשמו את מזהה ה-commit שמופיע. בדיקת המערכת של סקריפט ההתקנה, גם היא קריאה בלבד:

```bash
sh ~/m17link-src/gateway/deployment/raspberry-pi/inspect.sh | tee ~/m17link-logs/01_inspect.txt
```

```bash
sh ~/m17link-src/gateway/deployment/raspberry-pi/check-deps.sh | tee ~/m17link-logs/02_deps.txt
```

`check-deps.sh` מדפיס את פקודת ה-apt החסרה ואינו מריץ אותה. על המחשב הזה (כולל Pluto, קול, ובניית אפליקציית הווב):

```bash
sudo apt install -y python3-venv cmake build-essential ffmpeg libcodec2-1.0 libiio0 libiio-utils sqlite3 nodejs npm
```

```bash
node --version; python3 --version
```

**מצופה:** ‏Node ‏18 ומעלה, ‏Python ‏3.11 ומעלה. הרצה שנייה של `check-deps.sh` לא אמורה לדווח על חבילה חובה חסרה.

> ההורדות (חבילות apt, ‏npm ו-pip) עוברות דרך ה-LTE: בערך כמה מאות MB בפעם הראשונה (הערכה, לא נמדד).

## שלב 3: בניית חבילת ההתקנה (על ה-Pi)

```bash
sh ~/m17link-src/gateway/deployment/raspberry-pi/make-release.sh --out ~/m17link-dist | tee ~/m17link-logs/03_release.txt
```

**מה קורה:** אפליקציית הווב נבנית (‏npm), והקוד נארז ל-`~/m17link-dist/m17link-vgw-<גרסה>-<commit>.tar.gz` עם קובץ
`sha256` לצדו. בתוך החבילה יש גם `SHA256SUMS` לכל קובץ. הסקריפט מסרב לארוז טוקנים, מסדי נתונים וקבצי רדיו.

```bash
cd ~/m17link-dist && sha256sum -c m17link-vgw-*.tar.gz.sha256
```

```bash
tar xzf m17link-vgw-*.tar.gz && cd "$(ls -d m17link-vgw-*/ | head -n 1)" && cat RELEASE
```

**מצופה:** `...: OK`, ואחריו שם הגרסה ו-`web=1`.

**שחזור זהה (reproducible):** החבילה נבנית מזמן ה-commit ולא משעון המחשב, עם סדר קבצים קבוע ובלי חותמת זמן ב-gzip.
אותו commit נותן אותו SHA256. אפשר לבדוק: בנו פעמיים לתיקיות שונות והשוו.

```bash
sh ~/m17link-src/gateway/deployment/raspberry-pi/make-release.sh --out ~/m17link-dist2 && sha256sum ~/m17link-dist*/m17link-vgw-*.tar.gz
```

**מצופה:** שני ה-SHA256 זהים. אם יש שינויים שלא נעשה להם commit, שם הקובץ מסתיים ב-`-dirty` (לא לפרוס חבילה כזו).

**הודעות עם אישור קבלה (ברירת מחדל: כבוי):** `messaging.reliable.enabled = false` ו-`allow_physical = false`. גם אם מפעילים,
Pluto / SDR מפוצל ו-DM32 שולחים SMS רגיל ("לא נתמך") עד שה-SDR מחזיר אישורי VD (R-SDR-1) ועד שמאושר שלב חומרה
(REL-5). הודעה לעולם לא מסומנת "נמסרה" בלי אישור קבלה אמיתי ותואם.

## שלב 4: התקנה

מתוך תיקיית החבילה שנפתחה (ממשיכים מהשלב הקודם):

```bash
sudo sh ./deployment/raspberry-pi/install.sh --with-pluto | tee ~/m17link-logs/04_install.txt
```

**מצופה בפלט:**

- `release files verified (SHA256SUMS)`;
- `pyadi-iio installed (Pluto backends)`. אם מופיעה אזהרה במקומו, בדקו ש-`libiio0` מותקן ונסו שוב;
- בניית `libm17link.so` ו-`self-test ok`;
- אזהרה על שער Phase 10, אם הוא מותקן (זה צפוי).

ההתקנה **לא** מפעילה את השירות. היא יוצרת את המשתמש `m17gw`, מתקינה ל-`/opt/m17link-gateway/releases/<שם>`, ומפנה
אליה את `/opt/m17link-gateway/current`. היא כותבת את `/etc/m17link-gateway/vehicle-gateway.toml` רק אם אינו קיים.

```bash
sudo grep -E "^(backend|tx_enabled|sharing_enabled|host|port) " /etc/m17link-gateway/vehicle-gateway.toml
```

**מצופה:** `backend = "simulator"`, ‏`tx_enabled = false`, ‏`sharing_enabled = false`, ‏`host = "127.0.0.1"`, ‏`port = 8480`.

## שלב 5: הגדרה ראשונה וטוקן מנהל

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/configure.sh
```

ענו כך:

| שאלה | תשובה |
|---|---|
| אות קריאה | אות הקריאה שלכם |
| סוג רדיו (backend) | `simulator` (בינתיים) |
| כתובת האזנה | `127.0.0.1`. לגישה מהטלפון דרך Tailscale: כתובת ה-`100.x.y.z` של ה-Pi. לא `0.0.0.0` |
| טלגרם | `mock` |
| ליצור טוקן מנהל? | כן |

הטוקן מוצג **פעם אחת**. שמרו אותו במנהל סיסמאות. לטוקן נוסף (למשל לטלפון):

```bash
sudo -u m17gw /opt/m17link-gateway/current/venv/bin/python -m m17link_vgw token create phone --role admin --config /etc/m17link-gateway/vehicle-gateway.toml
```

בדיקת ההגדרות:

```bash
sudo -u m17gw /opt/m17link-gateway/current/venv/bin/python -m m17link_vgw check-config --config /etc/m17link-gateway/vehicle-gateway.toml | tail -n 1
```

**מצופה:** `OK`.

## שלב 6: הפעלת הסימולטור

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/start.sh
```

```bash
/opt/m17link-gateway/current/deployment/raspberry-pi/status.sh | tee ~/m17link-logs/06_status.txt
```

**מצופה:** השירות `active (running)`, ובדיקת התקינות עוברת. הסימולטור יוצר תחנות מדומות, הודעות ומיקומים. שום דבר לא
משודר ושום הודעת טלגרם אמיתית לא נשלחת.

## שלב 6א: התקנה מבודדת (git worktree) ובדיקת 12 שעות

הערה: הכול כאן הוא סימולציה (SIMULATION). לא משדרים, לא נוגעים ברדיו ולא ב-Telegram אמיתי.
סקריפטי המעבדה ב-`~/m17link/DM32-M17-Link` נשארים כפי שהם: worktree מוסיף רק מטא-דאטה תחת `.git/worktrees/`.

```bash
git -C ~/m17link/DM32-M17-Link fetch origin feature/gateway
git -C ~/m17link/DM32-M17-Link worktree add --detach ~/m17link-gw/wt origin/feature/gateway
cd ~/m17link-gw/wt && sh gateway/deployment/raspberry-pi/check-deps.sh
sh gateway/deployment/raspberry-pi/make-release.sh --out ~/m17link-gw/dist
cd ~/m17link-gw/dist && sha256sum -c m17link-vgw-*.tar.gz.sha256 && tar xzf m17link-vgw-*.tar.gz
cd m17link-vgw-*/ && sudo sh ./deployment/raspberry-pi/install.sh --profile oldsdr-sim --start
```

גישה מהמחשב שלך (השירות מאזין ל-localhost בלבד): `ssh -L 8480:127.0.0.1:8480 oldsdr` ואז `http://127.0.0.1:8480`.
בדיקה שהווב נכלל בחבילה: `ls /opt/m17link-gateway/current/web/index.html`.

בדיקת עמידות 12 שעות (רצה ברקע, שורדת ניתוק SSH, כל הרצה בתיקיית ראיות חדשה שלא נמחקת):

```bash
sh /opt/m17link-gateway/current/deployment/raspberry-pi/run-endurance.sh start --hours 0.3   # הרצת ניסיון קצרה קודם (18 דקות; מתחת ל-0.25 שעה הסקריפט מסרב)
sh /opt/m17link-gateway/current/deployment/raspberry-pi/run-endurance.sh start --hours 12
sh /opt/m17link-gateway/current/deployment/raspberry-pi/run-endurance.sh status
```

הראיות ב-`~/m17link-evidence/endurance-<זמן>/`: `meta.txt`, `progress.json` (כל דקה), `run.log`, `result.json` (רק בסיום).
אם התהליך מת, נכתב `INTERRUPTED.txt` והקבצים נשמרים.

## שלב 7: גישה לאפליקציית הווב והתחברות

- **מה-Pi עצמו:** `http://127.0.0.1:8480`
- **ממחשב אחר ברשת, בלי לשנות את הגדרת ההאזנה:** מנהרת SSH מהמחשב שלכם:

```bash
ssh -L 8480:127.0.0.1:8480 <user>@oldsdr
```

ואז בדפדפן במחשב שלכם: `http://127.0.0.1:8480`.

- **מהטלפון:** רק אם בשלב 5 הגדרתם את כתובת ה-Tailscale: ‏`http://100.x.y.z:8480`.

**התחברות:** במסך הכניסה מדביקים את טוקן המנהל. הדפדפן מקבל עוגיית סשן (HttpOnly). כל המסכים זמינים בעברית
ובאנגלית (בורר שפה).

## שלב 8: בדיקת תקינות

שמירת הטוקן במשתנה, בלי שיישאר בהיסטוריית המסוף:

```bash
read -rs TOKEN
```

(מדביקים את הטוקן ולוחצים Enter. לא יוצג דבר.)

```bash
curl -s http://127.0.0.1:8480/api/v1/health; echo
```

**מצופה:** `{"ok":true,...}`. בדיקה זו לא דורשת התחברות.

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8480/api/v1/status
```

**מצופה:** `401` (בלי טוקן אין גישה).

```bash
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/v1/status | python3 -m json.tool | tee ~/m17link-logs/08_status.json
```

**מצופה:** `radio.backend` = `simulator`, ‏`radio.state` = `connected`, וב-`queue.detail` גבול התור (200).

```bash
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/v1/radio | python3 -m json.tool | grep -E '"(state|reason|tx_enabled|armed)"'
```

**מצופה בסימולטור:** `"state": "connected"`, ‏`"tx_enabled": false`, ‏`"armed": true` ו-`"reason": ""`. בסימולטור
ה"שידור" מדומה ולא מגיע לשום אנטנה, ולכן הוא לא דורש דריכה. עם Pluto (שלב 9) אותה בדיקה תראה `"reason": "tx_disabled"`.

## שלב 9: מעבר ל-Pluto, קליטה בלבד

**לפני שמתחילים:** ה-Pluto מחובר, ועל יציאת ה-TX שלו מחובר עומס דמה 50Ω. ‏`tx_enabled` נשאר `false`.

9.1. בדיקה שה-Pluto עונה (קריאה בלבד):

```bash
iio_info -s | tee ~/m17link-logs/09_iio_scan.txt
```

**מצופה:** ה-Pluto מופיע (בכתובת `ip:192.168.2.1` ו/או `usb:...`). רשמו את המספר הסידורי.

9.2. עצירת השער:

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/stop.sh
```

9.3. גיבוי קובץ ההגדרות ועריכתו:

```bash
sudo cp -a /etc/m17link-gateway/vehicle-gateway.toml /etc/m17link-gateway/vehicle-gateway.toml.before-pluto
```

```bash
sudo nano /etc/m17link-gateway/vehicle-gateway.toml
```

משנים **רק** את השורות האלה (מוסיפים את מה שחסר באותו מקטע):

```toml
[radio]
backend = "pluto"
frequency_hz = 433475000          # התדר שלכם
tx_enabled = false                # נשאר false!

[radio.pluto]
uri = "ip:192.168.2.1"            # או "usb:" לפי iio_info -s
sample_rate = 1000000
lo_offset_hz = 100000
rx_gain_mode = "slow_attack"
tx_attenuation_db = -89.75        # המינימום; ממילא לא משדרים
tx_freq_correction_hz = 0         # לא מעתיקים +3600 של יחידת המעבדה
rx_freq_correction_hz = 0
```

```bash
sudo -u m17gw /opt/m17link-gateway/current/venv/bin/python -m m17link_vgw check-config --config /etc/m17link-gateway/vehicle-gateway.toml | grep -E '"backend"|"tx_enabled"|^OK'
```

**מצופה:** `"backend": "pluto"`, ‏`"tx_enabled": false`, ‏`OK`.

9.4. אם לא התקנתם עם `--with-pluto`, מתקינים את pyadi-iio עכשיו (הוא מותקן שוב אוטומטית בכל עדכון כל עוד ה-backend
הוא Pluto):

```bash
sudo /opt/m17link-gateway/current/venv/bin/pip install "pyadi-iio>=0.0.17"
```

```bash
sudo -u m17gw /opt/m17link-gateway/current/venv/bin/python -c "import adi; print('pyadi-iio ok')"
```

9.5. הפעלה ובדיקה:

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/start.sh
```

```bash
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/v1/radio | python3 -m json.tool | tee ~/m17link-logs/09_radio.json
```

**מצופה:**

- `health.state` = `connected`;
- `tx_check.reason` = `tx_disabled`;
- מוני `health.modem` עולים עם הזמן, ו-`health.level_dbfs` הוא מספר.

אם המצב הוא `unavailable: device in use: ...`: תוכנה אחרת מחזיקה ב-Pluto (למשל `m17link_sdr` או שער Phase 10). השער
מחכה ומנסה שוב כל 15 שניות. הוא לא עוצר את התוכנה האחרת. החליטו איזו מהן תשתמש ב-Pluto.

9.6. קליטה מ-DM32: שלחו מה-DM32 הודעת SMS קצרה בעברית בהספק נמוך, ובדקו:

```bash
curl -s -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:8480/api/v1/messages?direction=in&limit=5" | python3 -m json.tool
```

**מצופה:** ההודעה מופיעה פעם אחת, בדיוק כפי שנשלחה. ב-`/api/v1/radio` מופיע עכשיו `health.modem.carrier_offset_hz`:
הסטיית התדר שנמדדה (בהרץ) של התחנה שנקלטה. זו מדידה בלבד. השער לא משנה תיקון תדר בעצמו.

רשימת הבדיקות המלאה של ה-Pluto (כולל ניתוק וחיבור מחדש): [PLUTO_PATH_REVIEW.md](../hardware/PLUTO_PATH_REVIEW.md),
סעיף 14, שלבים 0–8. שלבים 9–11 שם **משדרים** ודורשים החלטה שלכם.

## שלב 10: איסוף מידע לאבחון

```bash
D=~/m17link-logs/diag-$(date +%Y%m%d-%H%M); mkdir -p "$D"
```

```bash
/opt/m17link-gateway/current/deployment/raspberry-pi/status.sh > "$D/status.txt" 2>&1
```

```bash
sh /opt/m17link-gateway/current/deployment/raspberry-pi/inspect.sh > "$D/inspect.txt" 2>&1
```

```bash
sudo journalctl -u m17link-vgw --since "-2 hours" --no-pager > "$D/journal.txt"
```

```bash
curl -s -H "Authorization: Bearer $TOKEN" -o "$D/diagnostics.zip" http://127.0.0.1:8480/api/v1/diagnostics/export
```

```bash
cat /opt/m17link-gateway/current/RELEASE > "$D/release.txt"; vcgencmd get_throttled >> "$D/release.txt"; vcgencmd measure_temp >> "$D/release.txt"
```

```bash
tar -C ~/m17link-logs -czf "$D.tar.gz" "$(basename "$D")" && ls -l "$D.tar.gz"
```

### 10א. איסוף ראיות לסשן אינטגרציה

הסקריפט קורא בלבד: הוא לא משנה הגדרות, לא פותח רדיו ולא משדר. הוא אוסף את קבצי הבדיקה לארכיון אחד ומוסיף אליו טופס
(`EVIDENCE.md`) שאתם ממלאים ידנית. בכל שורה כותבים PASS, FAIL או NOT DONE. ‏NOT DONE היא תמיד תשובה מקובלת.

```bash
sudo TOKEN="$TOKEN" /opt/m17link-gateway/current/deployment/raspberry-pi/collect-evidence.sh
```

**מצופה בקובץ `release.txt`:**

- `m17link_sdr copies (G7, must be 1)`: רשימה עם נתיב אחד בלבד.
- `physical autonomy authorized (code constant): False`.

הטופס: [OPERATOR_EVIDENCE.md](../hardware/OPERATOR_EVIDENCE.md). יש בו את שלבי ה-Pluto ואת בדיקות ה-DM32 ‏H1–H6.
בדיקה H3 בודקת "היתפסות" של קו ה-PTT. בבדיקה הזו רושמים את המונה
`health.line.wire.counters.writes_while_radio_sending` (מצופה: 0).

קובץ האבחון (`diagnostics.zip`) עובר סינון סודות: טוקנים וסיסמאות מוסתרים. היומן (`journal.txt`) עובר אותו סינון
בתוך השער. ובכל זאת, עברו על הקובץ לפני שאתם שולחים אותו למישהו.

## שלב 11: חזרה בטוחה

**א. חזרה מ-Pluto לסימולטור** (ההגדרות הקודמות נשמרו בשלב 9.3):

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/stop.sh
```

```bash
sudo cp -a /etc/m17link-gateway/vehicle-gateway.toml.before-pluto /etc/m17link-gateway/vehicle-gateway.toml
```

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/start.sh
```

**ב. חזרה לגרסה הקודמת של השער** (אחרי עדכון):

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/rollback.sh
```

להחזרת מסד הנתונים מגיבוי מוסיפים `--restore-db <תיקיית גיבוי>` (התיקיות ב-`/var/lib/m17link-gateway/vehicle-backups`).
המסד הנוכחי נשמר לצדו.

**ג. גיבוי ידני** (נעשה גם אוטומטית כל לילה):

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/backup.sh
```

**ד. עצירה מלאה, בלי הפעלה באתחול:**

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/stop.sh --disable
```

**ה. הסרה** (נתונים, הגדרות וגיבויים **נשמרים**; שער Phase 10 לא נפגע):

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/uninstall.sh
```

מחיקה מלאה (`--purge`) מבקשת אישור נוסף ושומרת גיבוי אחרון ב-`/root`. אין צורך בה כדי לחזור למצב הקודם.

## שלב 12: עדכון לגרסה חדשה

```bash
cd ~/m17link-src && git pull --ff-only
```

חוזרים על שלב 3 (בניית חבילה), ואז מתוך התיקייה החדשה שנפתחה:

```bash
sudo sh ./deployment/raspberry-pi/upgrade.sh
```

העדכון מגבה, מתקין, מפעיל מחדש, בודק תקינות, וחוזר לבד לגרסה הקודמת אם הבדיקה נכשלת.

## תקלות נפוצות

| תסמין | מה לעשות |
|---|---|
| `port 8480 is in use` | `sudo ss -ltnp \| grep 8480`, ושינוי `[server] port` |
| השירות לא עולה | `sudo journalctl -u m17link-vgw -n 100 --no-pager`, ואז `check-config` (שלב 5) |
| ‏Pluto ‏`unavailable: pyadi-iio is not installed` | שלב 9.4 |
| ‏Pluto ‏`unavailable: device in use` | תוכנה אחרת מחזיקה ב-Pluto (שלב 9.5) |
| ‏Pluto ‏`reconnecting` | `iio_info -s`; כבל USB; ספק כוח (‏`vcgencmd get_throttled`) |
| `the release is incomplete or was changed` | החבילה נפגעה בהעתקה: פותחים אותה שוב (שלב 3) |
| אזהרת טמפרטורה | אוורור; ה-Pi 5 ברכב סגור מתחמם |

</div>
