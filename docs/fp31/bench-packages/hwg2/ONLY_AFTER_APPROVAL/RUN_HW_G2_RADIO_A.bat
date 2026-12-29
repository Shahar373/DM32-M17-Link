@echo off
rem SPDX-License-Identifier: MIT
rem REAL. Opens the cable's port. Only after the owner's written yes, dummy load on, TX inhibit on.
"%~dp0..\python\python.exe" -I -B -X utf8 "%~dp0..\program\hwg2.py" real
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
