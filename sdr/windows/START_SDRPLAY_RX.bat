@echo off
rem SPDX-License-Identifier: MIT
rem Receive only: an SDRplay receiver (RSP1A, RSP1B, ...) through SDRconnect (WebSocket Server on port 5454).
rem Uses the receiver SDRconnect has active unless device_name / device_serial is configured, or given here:
rem   START_SDRPLAY_RX.bat --device-name "<name exactly as CHECK_SDR.bat lists it>"
rem Forwards allowed messages to Telegram if enabled.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr run --source sdrconnect %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
