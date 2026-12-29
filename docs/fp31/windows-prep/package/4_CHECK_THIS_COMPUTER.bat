@echo off
rem SPDX-License-Identifier: MIT
rem Is this computer ready for the demonstration? Reads only; opens no serial port.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\check_computer.ps1" %* %M17_PREP_ARGS%
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
