# SPDX-License-Identifier: MIT
# The kit's launchers as the operator starts them, in Windows PowerShell 5.1 with a fixture kit (SYNTHETIC). ASCII only.
$ErrorActionPreference = 'Continue'
if ($PSVersionTable.PSVersion.Major -ne 5) { Write-Host "this is PowerShell $($PSVersionTable.PSVersion), not 5.1"; exit 1 }
$dir = Join-Path $env:TEMP ('fp3 ' + [char]0x05E8 + [char]0x05D3 + [char]0x05D9 + [char]0x05D5)
New-Item -ItemType Directory -Force $dir | Out-Null
$zip = Join-Path $env:TEMP 'fp3-fixture.zip'
python tools\fp3-kit\make_fp3_kit.py bidirectional --fixture --rf-repo firmware\_work\pr --out $zip
if ($LASTEXITCODE) { exit 1 }
Expand-Archive -LiteralPath $zip -DestinationPath $dir -Force
$kit = Join-Path $dir 'M17Link-FP3-TRX-FIXTURE-Kit'
$script:bad = 0

function Expect([string]$name, [int]$code, [string]$text, [scriptblock]$run) {
    $out = (& $run) -join "`n"
    $got = $LASTEXITCODE
    $ok = ($got -eq $code) -and $out.Contains($text)
    if ($ok) { Write-Host "[PASS] $name" } else { $script:bad++; Write-Host "[FAIL] $name (exit $got, wanted $code and '$text')`n$out" }
}
Expect 'FP3.bat verify' 0 'NOT INSTALLATION-READY' { & "$kit\FP3.bat" verify }
Expect 'FP3.ps1 verify' 0 'NOT INSTALLATION-READY' { powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$kit\FP3.ps1" verify }
Expect 'FP3.bat app' 0 'APPLICATION-ONLY' { & "$kit\FP3.bat" app }
Expect 'classify, a path with a space and Hebrew letters' 0 'APPLICATION-ONLY IMAGE' { & "$kit\FP3.bat" classify --file "$kit\M17Link-FP3-TRX-FIXTURE-APP-ONLY.bin" }
if (-not (Get-Content "$kit\FP3.ps1" -Raw).Contains('@pre -u -X utf8')) { $script:bad++; Write-Host '[FAIL] the launcher starts Python without -u: a piped output is held back' }
Expect 'read without --run starts nothing' 0 'Nothing was started' { & "$kit\FP3.bat" read --radio B --root "$dir\dm32-b" --other-root "$dir\dm32" --what read1 --port COM4 }
Expect 'read with a wrong port' 2 'must look like COM4' { & "$kit\FP3.bat" read --radio B --root "$dir\dm32-b" --other-root "$dir\dm32" --what read1 --port 4 }
Expect 'the exit code of a refusal comes through' 1 'KIT FAIL' {
    [IO.File]::AppendAllText("$kit\INSTALL_HE.md", 'x')
    & "$kit\FP3.bat" verify
}

# the radio backup kit, which the operator can use now
$zip = Join-Path $env:TEMP 'radio-backup.zip'
python tools\fp3-kit\make_backup_kit.py --rf-repo firmware\_work\pr --out $zip
if ($LASTEXITCODE) { exit 1 }
Expand-Archive -LiteralPath $zip -DestinationPath $dir -Force
$kit = Join-Path $dir 'M17Link-Radio-Backup-Kit'
Expect 'backup kit: verify' 0 'it holds no firmware' { & "$kit\FP3.bat" verify }
Expect 'backup kit: read without --run starts nothing' 0 'Nothing was started' { & "$kit\FP3.bat" read --radio B --root "$dir\dm32-b" --other-root "$dir\dm32" --what read1 --port COM4 }
Expect 'backup kit: no install' 1 'it holds no firmware' { & "$kit\FP3.bat" connected --radio B --port COM4 }
if ($script:bad) { exit 1 }
Write-Host 'all launcher checks passed'
exit 0
