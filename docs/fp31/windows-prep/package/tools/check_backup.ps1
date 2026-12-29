# SPDX-License-Identifier: MIT
# Is an existing backup of a radio whole? Files only: <folder>\backup\read1 and read2, as the FP3 kit made them. READ ONLY; no
# serial port; no radio. It shows no calibration data and no channel.
#   check_backup.ps1 [-FolderA C:\dm32] [-FolderB C:\dm32-b] [-NoOpen]        Exit code: 0 all present are whole, 3 not
param([string]$FolderA = 'C:\dm32', [string]$FolderB = 'C:\dm32-b', [string]$ReportDir, [switch]$NoOpen)
. (Join-Path $PSScriptRoot 'common.ps1')
$k = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'known_files.json'), [Text.Encoding]::UTF8) | ConvertFrom-Json
$radios = @(@{ L = 'A'; Call = 'SHAHAR-1'; Dir = $FolderA; Cal = 0x0B3000 }, @{ L = 'B'; Call = 'SHAHARG1'; Dir = $FolderB; Cal = 0x0A7000 })
$CAL_HEAD = '00400047ffffffff'; $body = ''; $allOk = $true; $any = $false; $pages = @{}

foreach ($r in $radios) {
	$script:rows = ''; $script:good = $true
	function Say([bool]$ok, [string]$what) {
		$script:rows += "<tr><td>$(if ($ok) { '✔ תקין' } else { '✘ לא תקין' })</td><td>$what</td></tr>`n"; if (-not $ok) { $script:good = $false }
	}
	$b = Join-Path $r.Dir 'backup'
	$body += "<h2>מכשיר $($r.L) · $(Ltr $r.Call)</h2><p>$(Ltr $b)</p>"
	if (-not (Test-Path -LiteralPath $b)) { $body += '<p>אין כאן תיקיית גיבוי.</p>'; $allOk = $false; Write-Host "Radio $($r.L): no backup folder at $b"; continue }
	$any = $true; $img = @{}
	foreach ($n in 'progmem.bin', 'q128.bin') {
		$len = if ($n -eq 'progmem.bin') { $PROGMEM } else { $DATAFLASH }; $he = if ($n -eq 'progmem.bin') { 'זיכרון התוכנה' } else { 'זיכרון הנתונים' }
		$p1 = Join-Path (Join-Path $b 'read1') $n; $p2 = Join-Path (Join-Path $b 'read2') $n
		if (-not ((Test-Path -LiteralPath $p1) -and (Test-Path -LiteralPath $p2))) { Say $false "$he`: חסרה אחת משתי הקריאות של $(Ltr $n)"; continue }
		$d1 = Read-File $p1
		Say ($d1.Length -eq $len) "$he`: הגודל $('{0:N0}' -f $d1.Length) בתים, צריך $('{0:N0}' -f $len)"
		Say ((Get-Sha $d1) -eq (Get-FileSha $p2)) "$he`: שתי הקריאות זהות"
		$img[$n] = $d1
		$body += "<p class=`"note`">$(Ltr $n) נקרא ב־$(Ltr ((Get-Item -LiteralPath $p1).LastWriteTime.ToString('yyyy-MM-dd HH:mm')))</p>"
	}
	if ($img.ContainsKey('q128.bin') -and $img['q128.bin'].Length -eq $DATAFLASH) {
		$q = $img['q128.bin']
		$at = @(); for ($a = 0x1000; $a -lt 0xC9000; $a += 4096) { if ($q[$a + 4095] -eq 2) { $at += $a } }
		$here = $at.Count -eq 1 -and $at[0] -eq $r.Cal -and ([BitConverter]::ToString($q, $r.Cal, 8) -replace '-', '').ToLowerInvariant() -eq $CAL_HEAD
		Say $here "דף הכיול נמצא במקום של מכשיר $($r.L)"
		if ($here) { $pages[$r.L] = Get-Sha $q $r.Cal 4096 }
	}
	if ($img.ContainsKey('progmem.bin') -and $img['progmem.bin'].Length -eq $PROGMEM) {
		$pm = $img['progmem.bin']; $w = Get-Word $pm $APP_BASE
		$what = if ((Get-Sha $pm $APP_BASE ([int]$k.recovery.size)) -eq $k.recovery.sha256) { 'תוכנת FP3 שמותקנת היום' } elseif ($w -eq $VENDOR_WORD) { 'קושחת היצרן, כלומר הגיבוי נעשה לפני FP2 ו־FP3' } elseif ($w -eq $RF_WORD) { 'תוכנה אחרת של הפרויקט' } else { 'לא מזוהה' }
		$body += "<p>מה יש בזיכרון התוכנה שבגיבוי: <b>$what</b>.</p>"
	}
	$body += "<table>$script:rows</table>"
	Write-Host "Radio $($r.L): $(if ($script:good) { 'whole' } else { 'NOT whole' })"
	if (-not $script:good) { $allOk = $false }
}
if ($pages.Count -eq 2 -and $pages['A'] -eq $pages['B']) { $allOk = $false; $body += '<p class="v bad">דף הכיול של A ושל B זהה: אחת התיקיות היא העתק של השנייה.</p>' }
$body += '<h2>מה הגיבוי הזה שווה</h2><p>זהו <b>תיעוד של היום שבו נקרא</b>. ערוצים והגדרות שהשתנו מאז אינם בו, ואף כלי של הפרויקט לא כותב בחזרה את זיכרון הנתונים. לפני התקנה צריך גיבוי חדש, ולזה דרוש חיבור של המכשיר, שעדיין לא אושר.</p><p>הקבצים פרטיים: יש בהם כיול, ערוצים, אנשי קשר וייתכן שגם מפתחות. לא מעלים אותם לשום מקום.</p>'
if ($allOk) { $c = 'ok'; $v = 'הגיבויים הקיימים שלמים.' } elseif ($any) { $c = 'warn'; $v = 'לא כל הגיבויים קיימים ושלמים. הפירוט למטה.' } else { $c = 'warn'; $v = 'לא נמצאו גיבויים בתיקיות הרגילות.' }
Write-Report 'backup' 'בדיקת גיבויים קיימים' $c $v $body $ReportDir (-not $NoOpen)
exit $(if ($allOk) { 0 } else { 3 })
