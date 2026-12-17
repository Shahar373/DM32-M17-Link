# התקנת מודם ה-SDR של M17Link

המדריך מתקין את חבילת `m17link-sdr` (תיקייה `sdr/`) על מחשב פיתוח, על Raspberry Pi או על Windows. ההתקנה לא ניגשת
לחומרה ולא משדרת. אחרי ההתקנה אפשר להריץ את כל הבדיקות הסינתטיות בלי מכשיר מחובר.

> **בטיחות:** אף פקודה במדריך הזה לא משדרת RF. השידור נמצא רק בבדיקות מסוג T שב-`LAB_VALIDATION_HE.md`, והוא דורש
> עומס דמה (dummy load), מנחת ואישור מפורש של המפעיל.

## 1. דרישות

| רכיב | חובה? | הערה |
|---|---|---|
| Python 3.10 ומעלה | חובה | נבדק על 3.13 (HOST x86_64) ועל 3.12 ב-CI (ARM64) |
| numpy 1.24 ומעלה | חובה | מותקן אוטומטית |
| ספריית הליבה `libm17link` | חובה לפענוח | נבנית עם cmake מתוך המאגר |
| ה-SDK של m17link (`host/sdk/python`) | חובה לפענוח | נמצא אוטומטית כשעובדים מתוך המאגר |
| libcodec2 | לקול בלבד | `apt install libcodec2-dev` |
| pyadi-iio + pylibiio | ל-Pluto בלבד | `pip install ./sdr[pluto]` |
| SoapySDR | למקור `--source soapy/pluto` בלבד | מגיע עם SoapySDR או PothosSDR, לא מ-pip |
| matplotlib, psutil | לגרפים ולמדידות ביצועים | `[plotting]`, `[benchmark]` |

## 2. Linux (מחשב פיתוח או Raspberry Pi OS 64-bit)

הפקודות רצות משורש המאגר.

```bash
sudo apt install -y build-essential cmake python3-venv libcodec2-dev
```

```bash
cmake -S . -B build && cmake --build build --target m17link_core
```

```bash
python3 -m venv .venv-sdr && . .venv-sdr/bin/activate
```

```bash
pip install "./sdr[testing,plotting,benchmark]"
```

אם יש Pluto (לבדיקות המעבדה בלבד):

```bash
pip install "./sdr[pluto]"
```

### בדיקת ההתקנה

```bash
m17link-sdr doctor
```

הפלט הצפוי: שורת `[OK ]` עבור numpy, עבור `m17link SDK + libm17link` ועבור `single m17link_sdr copy`. השורה האחרונה
היא תמיד `Nothing was transmitted; no device was configured.` קוד יציאה 3 אומר שחסרה תלות חובה, והשורה המסומנת
`[!! ]` מציינת איזו.

```bash
m17link-sdr compat-check
```

הפקודה מריצה 25 בדיקות תאימות ל-M17 (CRC, Golay, קונבולוציה, ניקוב, מילות סנכרון, SMS בעברית) מול מקודד הייחוס
העצמאי. כולן צריכות לעבור.

```bash
python -m pytest -q sdr/tests
```

## 3. העתק אחד בלבד של החבילה

שער ה-Raspberry Pi מוסיף את `sdr/` של המאגר ל-`sys.path` (`gateway/.../_paths.py`). אם `m17link-sdr` מותקן גם ב-venv,
ההעתק המותקן מסתיר את העתק המאגר. `doctor` מדווח על כך בשורה `single m17link_sdr copy`. אחרי עדכון המאגר, התקינו
מחדש (`pip install ./sdr`) או הסירו את ההעתק המותקן (`pip uninstall m17link-sdr`).

## 4. Windows

בתיקייה `sdr/windows/` יש קובצי bat קיימים (`INSTALL_SDR.bat`, `CHECK_SDR.bat`, `TEST_OFFLINE.bat` ועוד). הם לא שונו
בענף הזה. אחרי `INSTALL_SDR.bat` אפשר להריץ באותו חלון:

```bash
python -m m17link_sdr doctor
```

```bash
python -m m17link_sdr compat-check
```

הליבה ב-Windows היא `m17link.dll`. אם היא לא נמצאת, הגדירו את `M17LINK_LIB` לנתיב המלא של הקובץ.

> הסקריפטים `telegram_to_m17.py` ו-`telegram_rc1_once.py` נמצאים רק במחשב ה-Windows של המפעיל. הם לא חלק מהמאגר
> ולא נבדקו בענף הזה.

## 5. בדיקות ראשונות בלי חומרה

```bash
m17link-sdr loopback
```

```bash
m17link-sdr impairment-test --preset quick
```

```bash
m17link-sdr voice-loopback --golden --mode 3200
```

```bash
m17link-sdr modem-bench --rate 250k --seconds 5
```

כל התוצאות מסומנות SYNTHETIC או HOST. הן לא תוצאות RF ולא תוצאות Raspberry Pi.

## 6. קודי יציאה

| קוד | משמעות |
|---|---|
| 0 | הצלחה |
| 1 | הבדיקה נכשלה |
| 2 | שימוש שגוי או קובץ חסר |
| 3 | חסרה תלות חובה |

## 7. הסרה

```bash
pip uninstall m17link-sdr
```

ההסרה לא נוגעת בפרופילי כיול (`--save-profile`), בהקלטות או בתוצאות. הם נשמרים בנתיבים שהמפעיל בחר.
