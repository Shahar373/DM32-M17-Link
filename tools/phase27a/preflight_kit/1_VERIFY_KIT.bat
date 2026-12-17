@echo off
rem M17Link RC1 offline preflight kit: check the kit's own files against SHA256SUMS.txt
rem Reads files only. It never opens a serial port, never flashes and never transmits.
setlocal
set "HERE=%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% "%HERE%rc1_preflight_kit.py" verify %*
set RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %RC%
