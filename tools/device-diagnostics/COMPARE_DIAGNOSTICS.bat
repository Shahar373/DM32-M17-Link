@echo off
rem SPDX-License-Identifier: MIT
rem Compares two snapshots (snapshot.json files from COLLECT_DIAGNOSTICS or the demo). Offline.
setlocal
call "%~dp0_env.bat" || ((if not defined M17_NOPAUSE pause) & exit /b 9)
set /p "BEFORE=Path of the BEFORE snapshot.json (drag the file here): "
set /p "AFTER=Path of the AFTER snapshot.json (drag the file here): "
%DD_PY% "%~dp0devdiag.py" compare %BEFORE% %AFTER%
set "RC=%ERRORLEVEL%"
%DD_PY% "%~dp0devdiag.py" open
if not defined M17_NOPAUSE pause
exit /b %RC%
