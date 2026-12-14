@echo off
rem SPDX-License-Identifier: MIT
rem Writes a diagnostics ZIP for a support request. Leaves out the Telegram token, chat ID, allow-lists, message text and IQ unless you ask. Sends nothing.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr export-diagnostics %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
