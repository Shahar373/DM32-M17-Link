@echo off
rem SPDX-License-Identifier: MIT
rem The same with a made-up cable that presses PTT when a port opens.
"%~dp0python\python.exe" -I -B -X utf8 "%~dp0program\hwg2.py" demo flash
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
