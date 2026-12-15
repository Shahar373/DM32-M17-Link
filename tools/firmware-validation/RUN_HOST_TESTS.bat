@echo off
rem SPDX-License-Identifier: MIT
rem Runs the toolkit's tests on this PC (HOST). Opens no device.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
%FWV_PY% "%~dp0fwval.py" host-tests
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
