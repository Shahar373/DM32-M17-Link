<div dir="rtl">

# התקנה ראשונה על Raspberry Pi 5: הנוהל המינימלי (חבילת oldsdr-sim)

**מה מותקן:** אפליקציית הווב (עברית), DM32 **מדומה** (SIMULATED) ומכשיר שטח אחד מוגדר, בלי רדיו, בלי RF, בלי טלגרם אמיתי.
הודעות עם אישור קבלה (reliable) **כבויות** כברירת מחדל. החבילה אינה מאשרת פעילות פיזית ללא השגחה.
פירוט מלא: [RUNBOOK_OLDSDR_HE.md](RUNBOOK_OLDSDR_HE.md) (שלבים 0 עד 8) ו-[INSTALLATION_HE.md](INSTALLATION_HE.md).

1. הכנה והורדת קוד (אינטרנט נדרש רק כאן):

```bash
mkdir -p ~/m17link-logs && sudo apt update && sudo apt install -y git python3-venv cmake build-essential ffmpeg libcodec2-1.0 sqlite3 nodejs npm
```

```bash
git clone --branch feature/gateway https://github.com/Shahar373/DM32-M17-Link.git ~/m17link-src && cd ~/m17link-src && git log --oneline -1
```

2. בניית חבילה (פעמיים, השוואת SHA256 = שחזור זהה) ובדיקה:

```bash
sh ~/m17link-src/gateway/deployment/raspberry-pi/make-release.sh --out ~/m17link-dist | tee ~/m17link-logs/03_release.txt
```

```bash
sh ~/m17link-src/gateway/deployment/raspberry-pi/make-release.sh --out ~/m17link-dist2 && sha256sum ~/m17link-dist*/m17link-vgw-*.tar.gz
```

```bash
cd ~/m17link-dist && sha256sum -c m17link-vgw-*.tar.gz.sha256 && tar xzf m17link-vgw-*.tar.gz && cd "$(ls -d m17link-vgw-*/ | head -n 1)" && cat RELEASE
```

מצופה: `OK`, שני SHA256 זהים, ושם בלי `-dirty`.

3. התקנה והגדרה (backend = `simulator`, האזנה `127.0.0.1`, טלגרם `mock`; הטוקן מוצג פעם אחת):

```bash
sudo sh ./deployment/raspberry-pi/install.sh | tee ~/m17link-logs/04_install.txt
```

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/configure.sh
```

4. הפעלה ובדיקה (שירות הסימולטור, ואז DM32 מדומה בחלון נפרד):

```bash
sudo /opt/m17link-gateway/current/deployment/raspberry-pi/start.sh && /opt/m17link-gateway/current/deployment/raspberry-pi/status.sh
```

```bash
sh /opt/m17link-gateway/current/deployment/raspberry-pi/run-sim-dm32.sh --port 8481
```

פתחו `http://127.0.0.1:8481/radio` (מרחוק: `ssh -L 8481:127.0.0.1:8481`). בכרטיס "DM32" צריך להופיע **SIMULATED**, תפקיד המכשיר ומצב החיבור.

5. בדיקת התקנה יבשה ועמידות קצרה (אופציונלי, כ-20 דקות; ריצה אחת בלבד; מתוך קוד המקור, לא מהחבילה המותקנת):

```bash
DRYRUN_ENDURANCE_SMOKE=1 sh ~/m17link-src/gateway/deployment/test-dry-run.sh --web
```

6. עדכון וחזרה לגרסה קודמת: `upgrade.sh` ו-`rollback.sh` באותה תיקייה (ראו RUNBOOK שלב 11 ו-12). גיבוי: `backup.sh`.

**לא לעשות בסבב זה:** לחבר Pluto או DM32 אמיתי, להפעיל `tx_enabled`, להפעיל `messaging.reliable.enabled`/`allow_physical`, או טוקן טלגרם אמיתי.

</div>
