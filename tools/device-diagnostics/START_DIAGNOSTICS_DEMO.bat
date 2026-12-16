@echo off
rem SPDX-License-Identifier: MIT
rem The offline demo: SYNTHETIC snapshots (invented values) and a before/after comparison, then opens the report.
rem No radio, no serial port, no network.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
%DD_PY% "%~dp0devdiag.py" demo || (pause & exit /b 1)
%DD_PY% "%~dp0devdiag.py" open
pause
