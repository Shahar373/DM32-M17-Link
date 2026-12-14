@echo off
rem SPDX-License-Identifier: MIT
rem Offline end-to-end test on SYNTHETIC IQ (10 messages, Hebrew and English). No SDR, no Telegram, nothing transmitted.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr offline-test %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
