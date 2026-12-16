<!-- SPDX-License-Identifier: MIT -->
<div dir="rtl">

# דוח מסכם: שלב 26A, אבחון המכשיר ומוכנות לחומרה

סשן 3 מתוך שלושה, M17Link Preview 1. כל תוצאה מסומנת בסוג הראיה: HOST (בנייה או בדיקה במחשב), SIMULATION (סימולטור
המסך), SYNTHETIC (נתונים מומצאים), HARDWARE (מכשיר אמיתי). **בשלב הזה לא נבדק שום דבר על מכשיר אמיתי.**

## 1. מה נבנה

- **מודול אבחון לקריאה בלבד בקושחה** (overlay 1400, `CONFIG_M17LINK_DEVDIAG` 0/1/2, כבוי כברירת מחדל): זהות הקושחה, זמן
  פעולה וסיבת אתחול, רשומת קריסה (סוג ומשימה בלבד), ערימה, סימני מים של המחסניות בזמן ריצה, סוללה, מצב GPS (בלי
  קואורדינטות), מספר הודעות (בלי תוכן), מוני מנוע הקול, יומן שגיאות של 16 רשומות ב-RAM, ו-22 המונים של בדיקת השמע
  (`atest.*`) דרך מסנן קפדני. מבנים סטטיים בגודל קבוע, בלי הקצאות, בלי משימת רקע, בלי כתיבה לזיכרון הקבוע.
- **מסך "מידע על המכשיר"** ב-240×320, באנגלית ובעברית, עם ממשק רישום לתפריט Preview.
- **כלי איסוף למחשב** (`tools/device-diagnostics`): שבע בקשות קריאה קבועות בלבד, אישור בהקלדת READ, לוח HTML לא מקוון
  בעברית ובאנגלית (ימין לשמאל, כהה ובהיר), השוואת לפני ואחרי, חמישה קובצי `.bat` ל-Windows ומקבילים ל-Linux.
- **סקירה של מנתח הגיבויים** משלב 18, עם בדיקות קבועות שהוא נשאר לקריאה בלבד ופרטי, ומדריך Windows בעברית.
- **ערכת בדיקות חומרה**: 33 בדיקות בקבוצות A עד I, טופס תוצאות לא מקוון שמייצא JSON, ותבניות.
- 24 מסמכים ב-`docs/phase26a/` (22 המסמכים שנדרשו, סקירת יכולות התצפית ומדריך הגיבויים בעברית), ועוד אינדקס.

## 2. מה נמדד באמת ומה הודמה

| תחום | תוצאה | סוג |
|---|---|---|
| רמה 0 | הקושחה זהה בית לבית לקושחה בלי ה-overlay (lean, lean-net, experimental) | HOST |
| רמות 1 ו-2 | 0 אזהרות, שער המחסניות עבר, מרווחי UI ו-host לא השתנו, השמורות נשמרו | HOST |
| יחד עם PR #16 ו-PR #17 | שלושת ה-overlays חלים יחד; חמש בניות Preview עוברות את השער עם 0 אזהרות | HOST |
| מודול הקושחה | 160 בדיקות, 20,000 מחזורים, נקי תחת ASan ו-UBSan; כל תשובה עד 1024 בתים | HOST, SYNTHETIC |
| המונים של בדיקת השמע | המודול האמיתי של PR #17 דרך המסנן: 22 מפתחות התקבלו, 0 נדחו | HOST |
| כלי האיסוף | 80 בדיקות; שתי ריצות של 10,000 מחזורים בלי חריגה | HOST, SYNTHETIC |
| המסך | אנגלית, עברית, ערכים לא ידועים, סוללה חלשה, חזרה | SIMULATION |
| על מכשיר | **לא נבדק** | HARDWARE |

## 3. מדידות שאינן נתמכות

- **מצב טעינה**: ממשק המתח של DM32 לא מדווח עליו. מוצג תמיד כמקף.
- **זמני קודק**: רק בבניות עם Codec 2 1600 (experimental). ב-lean מוצג מקף. לבדיקת השמע יש מדידת זמן משלה.
- **עומס מעבד לכל משימה**: כבוי בכל הפרופילים (`CONFIG_TASK_CPU=0`), ולא נוסף.
- **טמפרטורה**: כבויה בבניות M17Link.
- **כשלי הקצאה**: אין מונה ב-heap_4, ולא נוסף hook. קריסה מחוסר זיכרון עדיין מופיעה ברשומת הקריסה.

## 4. מחסניות: מדידה בזמן ריצה מול חישוב סטטי

**כן, סימני מים בזמן ריצה נתמכים באמת ב-DM32**, לכל משימה (עד 16) ולמחסנית הפסיקות, דרך קוד קיים של RadioFoundry
(צביעת המחסנית, `configCHECK_FOR_STACK_OVERFLOW 2`, רישום משימות ב-`traceTASK_CREATE`, והמרה לבתים). המשימות
ב-lean: `start`, `host`, `input`, `radio`, `ui`, `audio`, `dmr`, `dmrrf`, `gps`, `Tmr_Svc`, `IDLE`, ועוד מחסנית
הפסיקות.

המספר בזמן ריצה הוא "העומק הגדול ביותר שנראה מאז ההדלקה". הוא לא הוכחה. ההוכחה היא הבדיקה הסטטית (`make stack-check`)
ושער המחסניות, ושניהם נשארו בתוקף. כל מספר מחסנית במאגר מסומן כרגע SYNTHETIC עד שבדיקה B4 תרוץ על מכשיר.

## 5. עלות בזיכרון ובביצועים

| פרופיל | רמה 1 | רמה 2 |
|---|---|---|
| lean | 7,580+ בתים flash, 1,200+ בתים RAM | 9,104+ flash, 1,416+ RAM |
| lean-net | 7,584+ / 1,200+ | 9,108+ / 1,416+ |
| experimental | 7,596+ / 1,208+ | 9,120+ / 1,416+ |

השמורות (32KiB flash ו-8KiB RAM) נשמרו בכל הבניות בפער גדול. במחשב, תמונת מצב ועיצוב שלושה מקטעים לוקחים כ-14 מיקרו-שניות.
על המכשיר זה לא נמדד. פירוט: [MEMORY_REPORT.md](MEMORY_REPORT.md), [PERFORMANCE.md](PERFORMANCE.md).

## 6. הסכמה

מקטעים בקישור הדיבאג: 50 `m17_diag`, 51 `m17_diag_audio`, 52 `m17_diag_err`, 53 `m17_diag_atest`. גרסת הסכמה 1,
גרסת המודול 1.0.0. בצד המחשב: `m17link.devdiag.v1`. מקף פירושו "לא נמדד", ואף פעם לא מוחלף ב-0. פירוט:
[TELEMETRY_SCHEMA.md](TELEMETRY_SCHEMA.md).

## 7. דוגמת דוח (SYNTHETIC)

הפלט של `devdiag.py parse` על הדוגמה `healthy_before` (שורות המחסנית לכל משימה הושמטו כאן):

```
DM32-M17-Link device diagnostics (SYNTHETIC)  overall: PASS
compatibility: OK (firmware schema 1, tool 1.0.0)

firmware   606f3fe-dirty  commit 0606f3fe+  profile m17link-lean  built 2025-12-16T00:00:00Z
hardware   DM-32UV  preset custom  diagnostics 1.0.0 level full
uptime     0d 00:10:00  last reset power
heap       free 4300 B  lowest 4012 B of 33152 B  [PASS]
stacks     lowest 248 B (IDLE)  [PASS]  source m17_stack
battery    7920 mV  82 %  ok  charging unknown
gps        present 1 enabled 1 fix 1 satellites 8 fix age 900 ms  (no coordinates)
messages   inbox 3/12 sent 1/8  (no contents)
audio      Codec 2 3200  enc 6100/9800 us  dec 3900/6400 us  underruns 0 late 0
audio test recorded mode 3200 last error none  codec 6050/9700 us  cycles 1 errors 0  (telemetry v1, no audio)
errors     0/16 entries, 0 events, 0 lost, worst unknown

unknown (13): identity.version_line, reset.requested_by, reset.previous_uptime_ms, reset.crash_kind, reset.crash_task, battery.charging, audio.test_state, audio.enc_cycles, audio.dec_cycles, audio.peak_us, audio.saturations, audio.buffer_used, audio.buffer_capacity
```

את הלוח המלא אפשר לראות בלי מכשיר: `START_DIAGNOSTICS_DEMO.bat`.

## 8. הוראות Windows בקצרה

1. `INSTALL_DIAGNOSTICS.bat` (פעם אחת).
2. `START_DIAGNOSTICS_DEMO.bat` להדגמה בלי מכשיר.
3. `COLLECT_DIAGNOSTICS.bat`: יציאה טורית, תווית, ואז READ.
4. `COMPARE_DIAGNOSTICS.bat` להשוואה, `OPEN_DIAGNOSTICS_REPORT.bat` לפתיחת הדוח.

מדריך מלא: [USER_GUIDE_HE.md](USER_GUIDE_HE.md). גיבויים: [BACKUP_GUIDE_HE.md](BACKUP_GUIDE_HE.md).

## 9. רשימת בדיקות החומרה

קבוצות: A מחשב בלבד, B מצב המכשיר, C מסך ומקלדת, D סוללה, E GPS, F אבחון שמע מקומי, G קליטה בלבד (SDR), H יציבות
לאורך זמן, I השוואה בסוף. 33 בדיקות, כולן **לא נבדקו**. כללי עצירה: נורת שידור או נושא ב-SDR עוצרים הכול.
[hardware_kit/CHECKLIST.md](hardware_kit/CHECKLIST.md), טופס: [hardware_kit/results_form.html](hardware_kit/results_form.html).

## 10. סיכונים

- שום דבר לא נבדק על מכשיר. החשש העיקרי הוא תזמון תמונת המצב על המעבד של המכשיר (לא נמדד) ותגובת הקישור בזמן קליטת קול.
- סימני המים בזמן ריצה עלולים להחמיא. מסלול שעוד לא רץ לא נכלל בהם.
- המיקום של overlay 1400 תלוי ב-1200 וב-1300 כפי שהם עכשיו. אם הם ישתנו שוב, צריך ליצור את 1400 מחדש.
- לפרופיל Preview עוד אין רצפות מחסנית משלו.

## 11. הוראות אינטגרציה

- **סדר**: PR #16, PR #17, ואז הענף הזה. אומת בעץ משולב.
- **תפריט Preview** (PR #16, IR-4): שורה `MM_DIAG` שקוראת ל-`m17l_devdiag_open()`, עם `M17L_DEVDIAG_MENU_ROW`.
- **הפעלה**: `M17LINK_PREVIEW_EXTRA="CONFIG_M17LINK_DEVDIAG=1 M17LINK_PROFILE=m17link-preview"`. לבדיקות חומרה: רמה 2,
  ועם `CONFIG_M17LINK_AUDIO_TEST=2` למקטע 53.
- **CI**: להוסיף `python -m pytest -q -p no:cacheprovider tests/device_diagnostics` ואת `tests/device_diagnostics/c/run.sh`.
- פירוט מלא: [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md).

## 12. ענף, קומיטים, PR ו-CI

- ענף: `feature/device-diagnostics`, שהתפצל מ-`develop` בקומיט 3112850.
- קומיטים עיקריים: fd4504c, 666e173, 1dfcc8d, 4b8c8af, 77714a9, 0501863, aa8ff83 ו-805746c (מסמכים). אחריהם יש קומיט נוסף שממלא את הסעיף הזה.
- PR: [Shahar373/DM32-M17-Link#18](https://github.com/Shahar373/DM32-M17-Link/pull/18), לענף `develop`. ה-PR לא מוזג.
- CI: מצב הבדיקות מופיע בלשונית Checks של ה-PR.

</div>
