@echo off
rem SPDX-License-Identifier: MIT
rem Finds the file of the FP3 program that is in the radios today. Reads only. Folders can be dropped on this file.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\find_recovery.ps1" %* %M17_PREP_ARGS%
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
