@echo off
rem SPDX-License-Identifier: MIT
rem Lists the serial ports by name. Opens none of them.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
%FWV_PY% "%~dp0fwval.py" ports
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
