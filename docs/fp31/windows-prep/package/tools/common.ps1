# SPDX-License-Identifier: MIT
# Shared by the read-only tools of the FP3.1 preparation package. Nothing here opens a serial port, starts a flashing tool,
# or deletes, moves or changes a file of the owner. The only thing written is the HTML report, in the reports folder.
# Windows PowerShell 5.1 and PowerShell 7. The console text is English because the Windows console does not draw Hebrew in order.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
Add-Type -AssemblyName System.IO.Compression
$script:PkgRoot = Split-Path -Parent $PSScriptRoot
$APP_BASE = 0xC000; $APP_REGION = 901120; $PROGMEM = 1048576; $DATAFLASH = 16777216
$RF_WORD = '80c02070'; $VENDOR_WORD = '2c1101c0'

function Get-Sha([byte[]]$b, [int]$offset = 0, [int]$count = -1) {
	if ($count -lt 0) { $count = $b.Length - $offset }
	$h = [Security.Cryptography.SHA256]::Create()
	try { return ([BitConverter]::ToString($h.ComputeHash($b, $offset, $count)) -replace '-', '').ToLowerInvariant() } finally { $h.Dispose() }
}
function Open-Read([string]$path) {
	# read access only, and others may keep using the file
	return New-Object IO.FileStream($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]'ReadWrite,Delete')
}
function Get-FileSha([string]$path) {
	$s = Open-Read $path; $h = [Security.Cryptography.SHA256]::Create()
	try { return ([BitConverter]::ToString($h.ComputeHash($s)) -replace '-', '').ToLowerInvariant() } finally { $h.Dispose(); $s.Dispose() }
}
function Read-Stream($s, [long]$length) {
	$b = New-Object byte[] $length; $at = 0
	while ($at -lt $length) { $n = $s.Read($b, $at, $length - $at); if ($n -le 0) { throw 'the file is shorter than it says' }; $at += $n }
	return , $b
}
function Read-File([string]$path) {
	$s = Open-Read $path
	try { return , (Read-Stream $s $s.Length) } finally { $s.Dispose() }
}
function Get-Word([byte[]]$b, [int]$at) {
	if ($b.Length -lt $at + 4) { return '' }
	return ([BitConverter]::ToString($b, $at, 4) -replace '-', '').ToLowerInvariant()
}
function Test-Blank([byte[]]$b, [int]$from, [int]$to) {
	for ($i = $from; $i -lt $to; $i++) { if ($b[$i] -ne 0xFF) { return $false } }
	return $true
}
function Esc([string]$t) { return ($t -replace '&', '&amp;' -replace '<', '&lt;' -replace '>', '&gt;' -replace '"', '&quot;') }
function Ltr([string]$t) { return '<bdi dir="ltr"><code>' + (Esc $t) + '</code></bdi>' }

function Write-Report([string]$name, [string]$title, [string]$verdictClass, [string]$verdict, [string]$body, [string]$reportDir, [bool]$open) {
	if (-not $reportDir) { $reportDir = Join-Path $script:PkgRoot 'reports' }
	try { [void][IO.Directory]::CreateDirectory($reportDir) } catch { $reportDir = [IO.Path]::GetTempPath() }
	$path = Join-Path $reportDir ($name + '-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.html')
	$html = @"
<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><title>$title</title><style>
body{font:17px/1.6 "Segoe UI",Arial,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1b1f24;background:#fff}
h1{font-size:1.6rem}h2{font-size:1.2rem;margin-top:2rem}table{border-collapse:collapse;width:100%}
td,th{border:1px solid #c9d1d9;padding:.45rem .6rem;text-align:start;vertical-align:top}th{background:#f3f5f7}
code{font:14px Consolas,monospace;overflow-wrap:anywhere}.v{padding:1rem;border-inline-start:8px solid;margin:1rem 0;font-size:1.1rem}
.ok{border-color:#1a7f37;background:#eaf7ee}.warn{border-color:#b35900;background:#fff5e6}.bad{border-color:#c1121f;background:#fdecee}
.note{color:#4b5563}</style></head><body><h1>$title</h1><div class="v $verdictClass">$verdict</div>
$body
<p class="note">הדוח נוצר ב־$(Ltr (Get-Date -Format 'yyyy-MM-dd HH:mm')) ונשמר רק במחשב הזה. הכלי קורא קבצים בלבד: הוא לא פתח יציאה טורית, לא פנה למכשיר ולא שינה, העביר או מחק קובץ.
בדוח יש שמות תיקיות מהמחשב שלך. לא מעלים אותו לאתר ציבורי.</p></body></html>
"@
	[IO.File]::WriteAllText($path, $html, (New-Object Text.UTF8Encoding($true)))
	Write-Host ''
	Write-Host "Report: $path"
	if ($open) { try { Start-Process $path } catch { Write-Host 'Open the report by hand.' } }
}
