@echo off
rem SPDX-License-Identifier: MIT
rem Phase 9 part A: which firmware is on the radio now? Read only: version, support (image hash), view m17link,
rem KISS GET_INFO/GET_STATUS. Nothing is flashed, nothing is transmitted, no setting is written.
rem   A_identify.bat [COMn]          default COM4. Close Studio and every other program using the port first.
setlocal
set HERE=%~dp0
set PORT=%1
if "%PORT%"=="" set PORT=COM4
py -3.12 "%HERE%..\tools\diagnostics\fw_identify.py" identify --port %PORT% --client "%HERE%..\tools\rfoundry\rfoundry_debug.py" --kiss --out "%HERE%..\results\A_installed_%RANDOM%"
if errorlevel 2 (echo. & echo Bad input: nothing was sent to the radio.) else if errorlevel 1 (echo. & echo NOT IDENTIFIED or a request failed: stop here and send the results folder. Do not flash.) else (echo. & echo Identified. Send the results folder before any next step.)
endlocal
