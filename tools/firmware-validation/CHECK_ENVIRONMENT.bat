@echo off
rem SPDX-License-Identifier: MIT
rem Checks Python, the virtual environment, pyserial and the repository files. Opens no device.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
%FWV_PY% "%~dp0fwval.py" check
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
