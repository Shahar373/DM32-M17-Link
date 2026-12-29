@echo off
rem SPDX-License-Identifier: MIT
rem What the reports say so far. Opens no port.
"%~dp0..\python\python.exe" -I -B -X utf8 "%~dp0..\program\st02run.py" result
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
