@echo off
rem SPDX-License-Identifier: MIT
rem Receive only: ADALM-Pluto through SoapySDR (driver=plutosdr). No transmit stream is ever opened.
call "%~dp0_m17sdr_env.bat" || goto :end
%M17_PY% -m m17link_sdr run --source pluto %*
:end
set M17_RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %M17_RC%
