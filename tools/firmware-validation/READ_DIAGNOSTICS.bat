@echo off
rem SPDX-License-Identifier: MIT
rem Identifies the installed firmware: version, support (the image hash the radio computes) and the m17link view.
rem READ ONLY: it sends only allowlisted read requests through RadioFoundry's debug client. It never flashes,
rem never transmits, never changes a setting and never writes the external flash.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
echo Serial ports on this PC (none is opened):
%FWV_PY% "%~dp0fwval.py" ports
set /p "PORT=Serial port of the radio cable (for example COM4): "
set /p "CLIENT=Path of RadioFoundry's tools\rfoundry_debug.py (Enter for the copy in firmware\_work): "
set "EXTRA="
if defined CLIENT (%FWV_PY% "%~dp0fwval.py" identify --port "%PORT%" --client "%CLIENT%" %EXTRA%) else (%FWV_PY% "%~dp0fwval.py" identify --port "%PORT%" %EXTRA%)
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
