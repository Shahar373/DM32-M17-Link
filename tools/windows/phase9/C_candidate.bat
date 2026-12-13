@echo off
rem SPDX-License-Identifier: MIT
rem Phase 9 part C: the Alpha 0.3 integration candidate, read only, after the operator installed it by hand.
rem   C_candidate.bat [COMn]
rem It identifies the image (it must be a Phase 9 candidate in known_images.json), reads the KISS status and runs the
rem no-RF resource collection (hw_collect, label C). Nothing is flashed or transmitted.
setlocal
set HERE=%~dp0
set PORT=%1
if "%PORT%"=="" set PORT=COM4
set OUT=%HERE%..\results\C_candidate_%RANDOM%
py -3.12 "%HERE%..\tools\diagnostics\fw_identify.py" identify --port %PORT% --client "%HERE%..\tools\rfoundry\rfoundry_debug.py" --kiss --out "%OUT%\identify"
if errorlevel 1 (echo. & echo The installed image is not identified: no measurement. & exit /b 1)
findstr /C:"phase9-candidate" "%OUT%\identify\identify.json" >nul || (echo. & echo The radio does not carry a Phase 9 candidate image: no measurement. & exit /b 1)
py -3.12 "%HERE%..\tools\diagnostics\hw_collect.py" collect --port %PORT% --client "%HERE%..\tools\rfoundry\rfoundry_debug.py" --label C --out "%OUT%\collect"
echo.
echo Results: %OUT%
endlocal
