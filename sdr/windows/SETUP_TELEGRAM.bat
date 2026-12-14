@echo off
rem SPDX-License-Identifier: MIT
rem Setup wizard: channel, SDR, allowed source callsigns, your Telegram bot token (typed, never shown) and private chat.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr setup %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
