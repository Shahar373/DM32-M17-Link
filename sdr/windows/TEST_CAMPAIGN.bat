@echo off
rem SPDX-License-Identifier: MIT
rem Offline regression campaign on SYNTHETIC IQ (100 messages: Hebrew, English, mixed, numbers, punctuation, length limits). No SDR, no Telegram, nothing transmitted.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr campaign --offline --count 100 %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
