@echo off
rem SPDX-License-Identifier: MIT
rem Are the backups in C:\dm32 and C:\dm32-b whole? Reads only; no radio.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\check_backup.ps1" %* %M17_PREP_ARGS%
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
