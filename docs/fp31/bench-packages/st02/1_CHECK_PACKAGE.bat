@echo off
rem SPDX-License-Identifier: MIT
rem Compares every file of this package with SHA256SUMS.txt. Reads only.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\check_package.ps1" %* %M17_PREP_ARGS%
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
