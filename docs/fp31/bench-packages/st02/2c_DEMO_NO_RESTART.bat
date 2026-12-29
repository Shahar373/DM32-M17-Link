@echo off
rem SPDX-License-Identifier: MIT
rem The same, and the radio does not restart when asked.
"%~dp0python\python.exe" -I -B -X utf8 "%~dp0program\st02run.py" demo norestart
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
