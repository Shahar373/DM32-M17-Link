@echo off
rem SPDX-License-Identifier: MIT
rem The last question of the real check. Opens no port.
"%~dp0..\python\python.exe" -I -B -X utf8 "%~dp0..\program\hwg2.py" after-restart
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
