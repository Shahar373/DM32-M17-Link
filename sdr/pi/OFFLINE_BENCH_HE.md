# מבחן מקלטים לא־מקוון על Raspberry Pi 5 (קבצי IQ בלבד)

**לא מתחבר לרדיו, לא משדר, לא שולח הודעות Telegram.** מריץ את אותם קבצי IQ (SigMF) דרך שלושה מקלטים –
`baseline`, `modem`, ו־`coherent` (מחקר בלבד, PR #33, אינו ברירת מחדל) – ומשווה פענוח, זמן CPU, מכפיל זמן־אמת וזיכרון.

```bash
cd ~/DM32-M17-Link && source .venv/bin/activate        # סביבת ה־Pi שכבר הותקנה בשלב A
export M17LINK_LIB=$PWD/build/core/libm17link.so
# 1. בדיקה עצמית עם IQ סינתטי (SYNTHETIC), 1 MS/s
python sdr/pi/offline_bench.py --make-synthetic /tmp/iq --rate 1000000 --repeat 3 --out /tmp/bench_synth
# 2. הקלטות אמיתיות של המפעיל (HARDWARE_RECORDING) – לא להעלות ל־git
python sdr/pi/offline_bench.py --recordings ~/recordings --repeat 3 --out /tmp/bench_real
```

להפעלת `coherent` (רק אם ענף המחקר נמצא ב־checkout): `PYTHONPATH=sdr/research python sdr/pi/offline_bench.py ...`.
בלי הענף הוא מדולג והדוח אומר זאת. המימוש של coherent הוא Python/NumPy מחקרי: על מחשב פיתוח הוא רץ בכ־0.5× זמן־אמת
(HOST, אינו מדידת Pi), ולכן אינו מועמד להפעלה חיה ב־Pi בצורה הנוכחית.

הפלט: `offline_bench.json` ו־`offline_bench.md`; התווית `FILE_REPLAY_PI` רק כשהריצה על Raspberry Pi (aarch64 + דגם ב־device-tree),
אחרת `FILE_REPLAY_HOST`. יש לדווח למפתחים: הקבצים, `offline_bench.json`, `vcgencmd get_throttled` לפני ואחרי, ומצב ה־governor.
