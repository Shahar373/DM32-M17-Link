@echo off
rem SPDX-License-Identifier: MIT
rem Is this computer ready? Opens no port.
"%~dp0python\python.exe" -I -B -X utf8 "%~dp0program\hwg2.py" preflight
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
