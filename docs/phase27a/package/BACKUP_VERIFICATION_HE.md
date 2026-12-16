<div dir="rtl">

# אימות הגיבויים (קריאה בלבד, בלי מכשיר)

הגיבויים פרטיים: הם לא נמצאים במאגר ולא בחבילה, ולא מעלים אותם לשום מקום.

## מה צריך להיות

| קובץ | גודל |
|---|---|
| `read1\progmem.bin`, `read2\progmem.bin` | 1,048,576 בתים כל אחד |
| `read1\q128.bin`, `read2\q128.bin` | 16,777,216 בתים כל אחד |
| `cal_page.bin` | דף הכיול שחולץ מ-0x0B3000 |
| `SHA256SUMS.txt` | הטביעות שנרשמו בזמן הגיבוי |

## בדיקה ב-PowerShell

```powershell
cd C:\dm32\backup
Get-FileHash -Algorithm SHA256 read1\progmem.bin, read2\progmem.bin, read1\q128.bin, read2\q128.bin, cal_page.bin
Get-Content SHA256SUMS.txt
```

עובר אם: כל טביעה זהה לרשומה ב-`SHA256SUMS.txt`, ושתי הקריאות של כל זיכרון זהות זו לזו.

## בדיקה בכלי הפרויקט

`tools/storage-analysis/storage_tools.py analyze` מנתח גיבוי בלי מכשיר (קריאה בלבד: לא משנה ולא מעתיק את הקבצים, ולא
מציג תוכן פרטי), ו-`tools/preflight/m17link_preflight.py` בודק את הגיבויים ואת קובץ הקושחה המקורית לפני כל התקנה.

אם משהו לא תואם: **לא מתקינים.** קודם מבררים למה.

</div>
