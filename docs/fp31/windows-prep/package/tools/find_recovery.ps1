# SPDX-License-Identifier: MIT
# Finds the file of the FP3 program that is in the radios today, by its whole content (size and complete SHA-256), never by its
# name. READ ONLY: no file is changed, moved, copied or deleted; no serial port; no radio.
#   find_recovery.ps1 [folder or file ...] [-NoOpen]      without a folder: the usual places
# Exit code: 0 the exact file was found, 3 only something that contains it, 4 nothing, 1 error
[CmdletBinding(PositionalBinding = $false)]
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Paths, [string]$Known, [string]$ReportDir, [switch]$NoOpen)
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not $Known) { $Known = Join-Path $PSScriptRoot 'known_files.json' }
$k = [IO.File]::ReadAllText($Known, [Text.Encoding]::UTF8) | ConvertFrom-Json
$want = $k.recovery.sha256; $size = [int]$k.recovery.size
$found = New-Object Collections.ArrayList; $unread = New-Object Collections.ArrayList; $script:looked = 0

function Test-Prefix([byte[]]$b, [int]$at) {
	# the application at $at, and 0xFF from its end to the codec slot, as the kit and the updater write it
	if ($b.Length -lt $at + $APP_REGION) { return $false }
	if ((Get-Sha $b $at $size) -ne $want) { return $false }
	return (Test-Blank $b ($at + $size) ($at + $APP_REGION))
}
function Get-Kind([byte[]]$b, [string]$name) {
	$sha = Get-Sha $b
	if ($b.Length -eq $size -and $sha -eq $want) { return @('EXACT', $sha, '') }
	foreach ($o in $k.others) { if ($sha -eq $o.sha256) { return @('OTHER', $sha, $o.name) } }
	if ((Get-Word $b 0) -eq $RF_WORD -and $b.Length -ge $APP_REGION -and (Test-Prefix $b 0)) {
		if ($b.Length -eq $APP_REGION) { return @('REGION', $sha, '') }
		return @('MERGED', $sha, '')
	}
	if ($b.Length -eq $PROGMEM) {
		if (Test-Prefix $b $APP_BASE) { return @('DUMP', $sha, '') }
		if ((Get-Word $b $APP_BASE) -eq $VENDOR_WORD) { return @('VENDOR', $sha, '') }
	}
	$hint = $false; foreach ($h in $k.name_hints) { if ($name.IndexOf($h, [StringComparison]::OrdinalIgnoreCase) -ge 0) { $hint = $true } }
	if ($b.Length -eq $size -or ($hint -and $b.Length -gt 100000)) { return @('LOOKALIKE', $sha, '') }
	return $null
}
function Add-Found([string]$path, [string]$inside, $kind, [long]$length) {
	[void]$found.Add((New-Object psobject -Property @{ Path = $path; Inside = $inside; Kind = $kind[0]; Sha = $kind[1]; Note = $kind[2]; Size = $length }))
	Write-Host ('  {0,-9} {1} {2}' -f $kind[0], $path, $inside)
}
function Search-Zip($stream, [string]$path, [string]$prefix, [int]$depth) {
	$z = New-Object IO.Compression.ZipArchive($stream, [IO.Compression.ZipArchiveMode]::Read, $true)
	try {
		foreach ($e in $z.Entries) {
			$isBin = $e.Name -like '*.bin' -and $e.Length -ge 100000 -and $e.Length -le $PROGMEM
			$isZip = $e.Name -like '*.zip' -and $e.Length -le 200MB -and $depth -lt 2
			if (-not ($isBin -or $isZip -or $e.Length -eq $size)) { continue }
			$s = $e.Open()
			try { $b = Read-Stream $s $e.Length } finally { $s.Dispose() }
			if ($isZip) {
				$m = New-Object IO.MemoryStream(, $b)
				try { Search-Zip $m $path ($prefix + $e.FullName + ' > ') ($depth + 1) } catch { [void]$unread.Add("$path > $($e.FullName)") } finally { $m.Dispose() }
				continue
			}
			$kind = Get-Kind $b $e.Name
			if ($kind) { Add-Found $path ($prefix + $e.FullName) $kind $e.Length }
		}
	} finally { $z.Dispose() }
}
function Search-File($f) {
	# a file that OneDrive keeps in the cloud only is not opened: opening it would download it
	if (([int]$f.Attributes -band 0x441000) -ne 0) { [void]$unread.Add("$($f.FullName) (cloud only)"); return }
	$isZip = $f.Extension -eq '.zip' -and $f.Length -le 1GB
	$isBin = $f.Extension -eq '.bin' -and $f.Length -ge 100000 -and $f.Length -le $PROGMEM
	if (-not ($isZip -or $isBin -or $f.Length -eq $size)) { return }
	$script:looked++
	try {
		if ($isZip) { $s = Open-Read $f.FullName; try { Search-Zip $s $f.FullName '' 0 } finally { $s.Dispose() }; return }
		$kind = Get-Kind (Read-File $f.FullName) $f.Name
		if ($kind) { Add-Found $f.FullName '' $kind $f.Length }
	} catch { [void]$unread.Add("$($f.FullName) ($($_.Exception.Message))") }
}
function Search-Folder([string]$dir) {
	$stack = New-Object Collections.Stack; $stack.Push($dir)
	while ($stack.Count) {
		$d = $stack.Pop()
		try { $items = @(Get-ChildItem -LiteralPath $d -Force) } catch { [void]$unread.Add($d); continue }
		foreach ($i in $items) {
			if ($i.PSIsContainer) { if (([int]$i.Attributes -band 0x400) -eq 0) { $stack.Push($i.FullName) } } else { Search-File $i }
		}
	}
}

$given = @($Paths | Where-Object { $_ })
if (-not $given.Count) {
	$given = @('C:\dm32', 'C:\dm32-b')
	if ($env:USERPROFILE) { foreach ($n in 'Downloads', 'Desktop', 'Documents', 'OneDrive\Desktop', 'OneDrive\Documents') { $given += (Join-Path $env:USERPROFILE $n) } }
}
$places = New-Object Collections.ArrayList; $seen = @{}
foreach ($p in $given) {
	$p = $p.Trim('"')
	if (-not (Test-Path -LiteralPath $p)) { Write-Host "Not there: $p"; continue }
	$full = (Get-Item -LiteralPath $p -Force).FullName
	if ($seen.ContainsKey($full)) { continue }
	$seen[$full] = 1; [void]$places.Add($full)
	Write-Host "Searching: $full"
	if (Test-Path -LiteralPath $full -PathType Container) { Search-Folder $full } else { Search-File (Get-Item -LiteralPath $full -Force) }
}
$list = @($found | Sort-Object Path, Inside -Unique)
$exact = @($list | Where-Object { $_.Kind -eq 'EXACT' }); $loose = @($exact | Where-Object { -not $_.Inside })
$holds = @($list | Where-Object { @('MERGED', 'REGION', 'DUMP') -contains $_.Kind })
$roots = @($loose | ForEach-Object { [IO.Path]::GetPathRoot($_.Path) } | Sort-Object -Unique)
$text = @{
	EXACT = 'זה הקובץ. כל 764,152 הבתים זהים לתוכנה הרשומה'
	REGION = 'אותה תוכנה, עם ריפוד עד סוף אזור היישום. נשמר כנראה על ידי כלי העדכון'
	MERGED = 'אותה תוכנה <b>ואחריה ה־codec הפרטי של מכשיר אחד</b>. מתאים רק למכשיר ששמו בקובץ. לא מעבירים לאיש ולא צורבים למכשיר השני'
	DUMP = 'קריאה מלאה של זיכרון התוכנה ובה התוכנה הזו. שייכת למכשיר אחד בלבד, ופרטית'
	VENDOR = 'גיבוי של קושחת היצרן. חשוב לשמור, אבל זו לא תוכנת FP3'
	OTHER = 'תוכנה מוכרת אחרת. <b>לא קובץ השחזור</b>'
	LOOKALIKE = 'השם או הגודל דומים, אבל <b>התוכן שונה. לא קובץ השחזור</b>'
}
if ($exact.Count) {
	$code = 0
	if ($roots.Count -ge 2) { $class = 'ok'; $v = "הקובץ המדויק נמצא ב־$($loose.Count) עותקים, בכוננים: $(($roots | ForEach-Object { Ltr $_ }) -join ', '). צריך לוודא שאלה שני התקנים נפרדים ולא שתי מחיצות של אותו דיסק." }
	elseif ($loose.Count) { $class = 'warn'; $v = "הקובץ המדויק נמצא, אבל רק בכונן אחד. צריך עוד עותק בהתקן אחר: ראה <b>שני עותקים</b> למטה." }
	else { $class = 'warn'; $v = 'הקובץ המדויק נמצא בתוך קובץ ZIP. צריך לחלץ אותו ולשמור שני עותקים: ראה <b>שני עותקים</b> למטה.' }
} elseif ($holds.Count) { $code = 3; $class = 'warn'; $v = 'הקובץ הנפרד לא נמצא, אבל נמצא קובץ שמכיל את אותה תוכנה בדיוק. לא משנים אותו. שולחים לנו רק את שורת הסוג וה־SHA-256, לא את הקובץ.' }
else { $code = 4; $class = 'bad'; $v = 'לא נמצא קובץ שזהה לתוכנה המותקנת. אין לבצע התקנה של FP3.1 עד שהוא נמצא. אפשר לגרור תיקייה או כונן אחר על <bdi dir="ltr"><code>5_FIND_RECOVERY_FILE.bat</code></bdi>.' }

$rows = ''
foreach ($f in $list) {
	$where = Ltr $f.Path; if ($f.Inside) { $where += '<br>בתוך ה־ZIP: ' + (Ltr $f.Inside) }
	$note = $text[$f.Kind]; if ($f.Note) { $note += '<br>' + (Ltr $f.Note) }
	$rows += "<tr><td>$where</td><td>$note</td><td>$('{0:N0}' -f $f.Size)</td><td>$(Ltr $f.Sha)</td></tr>`n"
}
$body = "<h2>מה חיפשנו</h2><p>$(Ltr $k.recovery.name)<br>גודל: $('{0:N0}' -f $size) בתים<br>SHA-256: $(Ltr $want)</p>"
if ($rows) { $body += "<h2>מה נמצא</h2><table><tr><th>קובץ</th><th>מה זה</th><th>בתים</th><th>SHA-256</th></tr>$rows</table>" }
$body += '<h2>שני עותקים</h2><ol><li>יוצרים תיקייה <bdi dir="ltr"><code>M17Link-Recovery</code></bdi> במחשב, ותיקייה באותו שם בדיסק־און־קי או בדיסק חיצוני.</li><li>מעתיקים את הקובץ (העתקה, לא העברה) לשתי התיקיות. המקור נשאר במקומו.</li><li>גוררים את שתי התיקיות יחד על <bdi dir="ltr"><code>5_FIND_RECOVERY_FILE.bat</code></bdi>. שתיהן צריכות להופיע כאן כ<b>״זה הקובץ״</b>.</li><li>מוציאים את ההתקן החיצוני ושומרים אותו במקום אחר.</li></ol>'
$body += "<h2>איפה חיפשנו</h2><ul>$(($places | ForEach-Object { '<li>' + (Ltr $_) + '</li>' }) -join '')</ul><p>קבצים שנבדקו: $script:looked</p>"
if ($unread.Count) { $body += "<h2>לא נבדק</h2><p>הקבצים האלה לא נקראו, למשל כי הם שמורים רק בענן או שאין הרשאה:</p><ul>$((@($unread) | Select-Object -First 40 | ForEach-Object { '<li>' + (Ltr $_) + '</li>' }) -join '')</ul>" }
Write-Host ''
Write-Host ('RESULT: {0} exact ({1} loose file(s) on {2} drive(s)), {3} that contain it, {4} not read' -f $exact.Count, $loose.Count, $roots.Count, $holds.Count, $unread.Count)
Write-Report 'recovery' 'קובץ השחזור של FP3' $class $v $body $ReportDir (-not $NoOpen)
exit $code
