@echo off
rem SPDX-License-Identifier: MIT
rem M17Link Preview 1 RC1: check the firmware file in this folder against FINAL_BUILD_EVIDENCE.json (same folder).
rem It reads two files and prints PASS or FAIL. It never flashes, never opens a port, never connects to anything.
setlocal
cd /d "%~dp0"
if not exist "FINAL_BUILD_EVIDENCE.json" (
  echo FAIL: FINAL_BUILD_EVIDENCE.json is not in this folder
  set rc=2
  goto end
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$e = Get-Content -Raw -Encoding UTF8 'FINAL_BUILD_EVIDENCE.json' | ConvertFrom-Json;" ^
  "$f = $e.image.file_name;" ^
  "if (-not (Test-Path -LiteralPath $f)) { Write-Host ('NOT FOUND: ' + $f + ' (build it with build_rc1.sh, or copy it here)'); exit 2 };" ^
  "$p = (Resolve-Path -LiteralPath $f).ProviderPath; $s = [Security.Cryptography.SHA256]::Create(); $h = -join ($s.ComputeHash([IO.File]::ReadAllBytes($p)) | ForEach-Object { $_.ToString('x2') }); $n = (Get-Item -LiteralPath $p).Length;" ^
  "Write-Host ('commit   ' + $e.source.commit);" ^
  "Write-Host ('file     ' + $f);" ^
  "Write-Host ('bytes    ' + $n + '   evidence ' + $e.image.bytes);" ^
  "Write-Host ('sha256   ' + $h);" ^
  "Write-Host ('evidence ' + $e.image.sha256);" ^
  "if ($h -eq $e.image.sha256 -and $n -eq [long]$e.image.bytes) { Write-Host 'PASS: the file matches the final-build evidence'; exit 0 } else { Write-Host 'FAIL: the file does not match. Do not use it.'; exit 1 }"
set rc=%errorlevel%
:end
if not defined M17_NOPAUSE pause
exit /b %rc%
