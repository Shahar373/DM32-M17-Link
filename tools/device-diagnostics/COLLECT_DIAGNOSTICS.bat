@echo off
rem SPDX-License-Identifier: MIT
rem Reads the device diagnostics of a radio that runs a DM32-M17-Link image built with CONFIG_M17LINK_DEVDIAG.
rem READ ONLY: it lists the exact requests and asks you to type READ before it connects. It sends only allowlisted
rem view requests through RadioFoundry's debug client. It never flashes, transmits, changes a setting, writes the
rem flash or reads memory by address. Nothing is uploaded: the results stay in the results folder.
setlocal
call "%~dp0_env.bat" || ((if not defined M17_NOPAUSE pause) & exit /b 9)
echo Serial ports on this PC (none is opened):
%DD_PY% "%~dp0devdiag.py" ports
set /p "PORT=Serial port of the radio cable (for example COM4): "
set /p "CLIENT=Path of RadioFoundry's tools\rfoundry_debug.py (Enter for the copy in firmware\_work): "
set /p "LABEL=A label for this snapshot (for example before-test, Enter for none): "
set "ARGS=--port "%PORT%""
if defined CLIENT set "ARGS=%ARGS% --client "%CLIENT%""
if defined LABEL set "ARGS=%ARGS% --label "%LABEL%""
%DD_PY% "%~dp0devdiag.py" collect %ARGS%
set "RC=%ERRORLEVEL%"
echo.
if not defined M17_NOPAUSE pause
exit /b %RC%
