@echo off
rem SPDX-License-Identifier: MIT
rem Reads every task's least free stack (m17_stack, or RadioFoundry's tasks section) and judges it.
rem READ ONLY: it sends only allowlisted read requests through RadioFoundry's debug client. It never flashes,
rem never transmits, never changes a setting and never writes the external flash.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
echo Serial ports on this PC (none is opened):
%FWV_PY% "%~dp0fwval.py" ports
set /p "PORT=Serial port of the radio cable (for example COM4): "
set /p "CLIENT=Path of RadioFoundry's tools\rfoundry_debug.py (Enter for the copy in firmware\_work): "
set /p "PROF=Profile of the installed image (for example m17link-lean; Enter if unknown): "
set "EXTRA="
if defined PROF set "EXTRA=--profile %PROF%"
if defined CLIENT (%FWV_PY% "%~dp0fwval.py" stack --port "%PORT%" --client "%CLIENT%" %EXTRA%) else (%FWV_PY% "%~dp0fwval.py" stack --port "%PORT%" %EXTRA%)
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
