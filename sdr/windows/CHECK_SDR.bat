@echo off
rem SPDX-License-Identifier: MIT
rem Checks Python, the M17 core, the SDRplay service, SDRconnect, competing SDR programs and the configuration. Read only. Add --online to also test the Telegram token.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr check %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
