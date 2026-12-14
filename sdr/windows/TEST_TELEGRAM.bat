@echo off
rem SPDX-License-Identifier: MIT
rem Sends one clearly labelled TEST message to your configured private chat. Nothing is transmitted on the air.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr telegram-test %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
