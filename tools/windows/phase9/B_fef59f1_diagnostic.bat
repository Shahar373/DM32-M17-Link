@echo off
rem SPDX-License-Identifier: MIT
rem Phase 9 part B: the Codec2 A/B diagnostic at fef59f1 (docs/development/NEXT_HARDWARE_TEST.md). Read only.
rem Flashing image A or B is a separate, manual, operator-approved step: this script never flashes.
rem   B_fef59f1_diagnostic.bat A|B [COMn]
rem A = m17link-c1a (the isolated baseline), B = m17link-c1a-ramfft (diagnostic only, never a daily image).
rem It first identifies the installed image and refuses to measure when it is not the one named.
setlocal
set HERE=%~dp0
set LABEL=%1
set PORT=%2
if "%PORT%"=="" set PORT=COM4
if /I "%LABEL%"=="A" set SHA=c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e
if /I "%LABEL%"=="B" set SHA=2dc9f39742944781ca94d240e24b5296ea4ea5f1905eb07e47f0089bafe8f0b1
if "%SHA%"=="" (echo usage: B_fef59f1_diagnostic.bat A^|B [COMn] & exit /b 2)
set OUT=%HERE%..\results\B_%LABEL%_%RANDOM%
py -3.12 "%HERE%..\tools\diagnostics\fw_identify.py" identify --port %PORT% --client "%HERE%..\tools\rfoundry\rfoundry_debug.py" --out "%OUT%\identify"
if errorlevel 1 (echo. & echo The installed image is not identified: no measurement. & exit /b 1)
findstr /C:"%SHA%" "%OUT%\identify\identify.json" >nul || (echo. & echo The radio does not carry image %LABEL% ^(%SHA%^): no measurement. & exit /b 1)
py -3.12 "%HERE%..\tools\diagnostics\hw_collect.py" collect --port %PORT% --client "%HERE%..\tools\rfoundry\rfoundry_debug.py" --label %LABEL% --sha256 %SHA% --out "%OUT%\collect"
echo.
echo Results: %OUT%. After both A and B: py -3.12 tools\diagnostics\hw_collect.py compare ^<A collect^> ^<B collect^>
endlocal
