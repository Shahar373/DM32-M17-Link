@echo off
rem SPDX-License-Identifier: MIT
rem Opens the folder with the receiver's session logs. Read only.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr logs-dir --open %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
