@echo off
rem SPDX-License-Identifier: MIT
rem Runs the whole read-only flow on synthetic radio answers (SIMULATION). Opens no device.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
%FWV_PY% "%~dp0fwval.py" simulate
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
