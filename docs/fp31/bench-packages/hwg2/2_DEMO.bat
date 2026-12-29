@echo off
rem SPDX-License-Identifier: MIT
rem The whole check on a made-up radio with a good cable. No cable, no serial library.
"%~dp0python\python.exe" -I -B -X utf8 "%~dp0program\hwg2.py" demo good
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
