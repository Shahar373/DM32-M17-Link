@echo off
rem SPDX-License-Identifier: MIT
rem Writes report.json, report.md and report.html over every result folder. Opens no device.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
%FWV_PY% "%~dp0fwval.py" report
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
