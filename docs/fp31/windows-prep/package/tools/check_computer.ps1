# SPDX-License-Identifier: MIT
# Is this computer ready for the demonstration, and is the driver of the CH340 cable known to it? READ ONLY. The devices are listed
# from what Windows already knows; no serial port is opened, so no control line moves.
param([string]$ReportDir, [switch]$NoOpen)
. (Join-Path $PSScriptRoot 'common.ps1')
$script:rows = ''; $script:need = $true
function Row([string]$what, [string]$value, [string]$ok) {
	$mark = @{ ok = '✔'; no = '✘'; info = '·' }[$ok]; if ($ok -eq 'no') { $script:need = $false }
	$script:rows += "<tr><td>$mark</td><td>$what</td><td>$value</td></tr>`n"
	$plain = $value -replace '<[^>]+>', ''; if ($plain -match '[\u0590-\u05FF]') { $plain = 'see the report' }
	Write-Host ('  [{0}] {1}' -f $ok, $plain)
}
$v = [Environment]::OSVersion.Version
Row 'Windows 10 או 11, ‏64 סיביות' (Ltr ("$v, 64-bit: " + [Environment]::Is64BitOperatingSystem)) $(if ($v.Major -ge 10 -and [Environment]::Is64BitOperatingSystem) { 'ok' } else { 'no' })
Row 'PowerShell' (Ltr "$($PSVersionTable.PSVersion)") 'ok'
$edge = $null
foreach ($e in 'ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA') {
	$base = [Environment]::GetEnvironmentVariable($e)
	if ($base) { foreach ($x in 'Microsoft\Edge\Application\msedge.exe', 'Google\Chrome\Application\chrome.exe') { $p = Join-Path $base $x; if (-not $edge -and (Test-Path -LiteralPath $p)) { $edge = $p } } }
}
Row 'דפדפן שפותח את Studio כחלון' $(if ($edge) { Ltr $edge } else { 'לא נמצאו Edge או Chrome. Studio ייפתח בדפדפן ברירת המחדל' }) $(if ($edge) { 'ok' } else { 'info' })
$drive = New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($PkgRoot))
$free = [math]::Round($drive.AvailableFreeSpace / 1GB, 1)
Row 'מקום פנוי, לפחות ‏1 GB' (Ltr "$free GB") $(if ($free -ge 1) { 'ok' } else { 'no' })
try {
	$ports = @(Get-CimInstance Win32_PnPEntity -Filter "DeviceID LIKE 'USB\\VID_1A86%'" | Where-Object { $_.Name })
	if ($ports.Count) {
		foreach ($p in $ports) { Row 'כבל CH340 שמחובר עכשיו' ((Ltr "$($p.Name)") + $(if ($p.ConfigManagerErrorCode) { " מנהל ההתקנים מדווח על תקלה $($p.ConfigManagerErrorCode)" } else { '' })) 'info' }
		foreach ($d in @(Get-CimInstance Win32_PnPSignedDriver -Filter "DeviceID LIKE 'USB\\VID_1A86%'")) { Row 'מנהל ההתקן של הכבל' (Ltr "$($d.DriverProviderName) $($d.DriverVersion)") 'info' }
	} else { Row 'כבל CH340' 'לא מחובר עכשיו. זה המצב הנכון להדגמה' 'info' }
} catch { Row 'כבל CH340' 'Windows לא החזיר רשימת התקנים' 'info' }
foreach ($d in 'C:\dm32', 'C:\dm32-b') { Row "תיקיית FP3 $(Ltr $d)" $(if (Test-Path -LiteralPath $d) { 'קיימת' } else { 'לא קיימת במחשב הזה' }) 'info' }
if ($script:need) { $c = 'ok'; $t = 'המחשב מתאים להדגמה.' } else { $c = 'bad'; $t = 'משהו חסר להדגמה. השורות המסומנות ✘ למטה.' }
Write-Report 'computer' 'בדיקת המחשב' $c $t "<table>$script:rows</table><p>הבדיקה לא פתחה את הכבל. מספר ה־COM והדרייבר מראים שהמחשב מכיר אותו, ולא שהוא בטוח לחיבור למכשיר.</p>" $ReportDir (-not $NoOpen)
exit $(if ($script:need) { 0 } else { 3 })
