@echo off
rem SPDX-License-Identifier: MIT
rem Opens the newest results folder in Explorer.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
%FWV_PY% "%~dp0fwval.py" open
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
