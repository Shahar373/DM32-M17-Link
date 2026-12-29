@echo off
rem SPDX-License-Identifier: MIT
rem REAL. Opens the cable's port, reads the radio's memory and restarts it once. Only after the owner's written yes.
"%~dp0..\python\python.exe" -I -B -X utf8 "%~dp0..\program\st02run.py" real
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
