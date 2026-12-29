@echo off
rem SPDX-License-Identifier: MIT
rem The three parts on a made-up radio. No cable, no serial library.
"%~dp0python\python.exe" -I -B -X utf8 "%~dp0program\st02run.py" demo good
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
