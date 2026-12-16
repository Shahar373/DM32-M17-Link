@echo off
rem SPDX-License-Identifier: MIT
rem Opens the newest report in the browser (the empty dashboard when there is none). Offline.
setlocal
call "%~dp0_env.bat" || ((if not defined M17_NOPAUSE pause) & exit /b 9)
%DD_PY% "%~dp0devdiag.py" open %*
