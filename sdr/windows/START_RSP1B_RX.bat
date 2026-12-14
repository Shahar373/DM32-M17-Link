@echo off
rem SPDX-License-Identifier: MIT
rem Receive only: RSP1B through SDRconnect (WebSocket Server on port 5454). Forwards allowed messages to Telegram if enabled.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr run --source sdrconnect %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
