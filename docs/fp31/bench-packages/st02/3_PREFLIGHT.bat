@echo off
rem SPDX-License-Identifier: MIT
rem This computer and the owner's files. Opens no port.
"%~dp0python\python.exe" -I -B -X utf8 "%~dp0program\st02run.py" preflight
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
