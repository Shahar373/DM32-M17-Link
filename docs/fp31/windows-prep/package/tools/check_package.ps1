# SPDX-License-Identifier: MIT
# Compares every file of this package with SHA256SUMS.txt. READ ONLY. Exit code: 0 all equal, 3 not.
# The list is inside the package, so it shows damage and changes; who made it is shown by comparing the ZIP's own SHA-256 with
# the one in Session 7's report.
param([string]$ReportDir, [switch]$NoOpen)
. (Join-Path $PSScriptRoot 'common.ps1')
$listed = @{}; $bad = @(); $n = 0
foreach ($line in [IO.File]::ReadAllLines((Join-Path $PkgRoot 'SHA256SUMS.txt'), [Text.Encoding]::UTF8)) {
	if ($line -notmatch '^([0-9a-f]{64})  (.+)$') { continue }
	$rel = $Matches[2]; $wanted = $Matches[1]; $listed[$rel] = 1; $n++
	$p = Join-Path $PkgRoot ($rel -replace '/', [IO.Path]::DirectorySeparatorChar)
	if (-not (Test-Path -LiteralPath $p)) { $bad += "missing: $rel" } elseif ((Get-FileSha $p) -ne $wanted) { $bad += "changed: $rel" }
}
$base = (Get-Item -LiteralPath $PkgRoot).FullName.TrimEnd('\', '/')
foreach ($f in Get-ChildItem -LiteralPath $base -Recurse -File -Force) {
	$rel = $f.FullName.Substring($base.Length + 1) -replace '\\', '/'
	if ($rel -like 'reports/*' -or $rel -eq 'SHA256SUMS.txt') { continue }
	if (-not $listed.ContainsKey($rel)) { $bad += "not in the list: $rel" }
}
if ($n -eq 0) { $bad += 'SHA256SUMS.txt is empty' }
Write-Host ("RESULT: {0} files checked, {1} problem(s)" -f $n, $bad.Count); $bad | ForEach-Object { Write-Host "  $_" }
if ($bad.Count) { $c = 'bad'; $v = 'החבילה לא שלמה. לא מפעילים ממנה כלום: מוחקים את התיקייה ומחלצים שוב מה־ZIP.'; $b = '<ul>' + (($bad | ForEach-Object { '<li>' + (Ltr $_) + '</li>' }) -join '') + '</ul>' }
else { $c = 'ok'; $v = "כל $n הקבצים זהים לרשימה."; $b = '<p>הרשימה נמצאת בתוך החבילה, ולכן היא מגלה קלקול או שינוי. כדי לדעת שזו החבילה הנכונה, משווים את ה־SHA-256 של קובץ ה־ZIP למספר שבדוח.</p>' }
Write-Report 'package' 'בדיקת החבילה' $c $v $b $ReportDir (-not $NoOpen)
exit $(if ($bad.Count) { 3 } else { 0 })
