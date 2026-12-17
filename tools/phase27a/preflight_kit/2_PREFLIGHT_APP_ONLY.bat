@echo off
rem M17Link RC1 offline preflight kit: stage A, the application-only RC1 image
rem Reads files only. It never opens a serial port, never flashes and never transmits.
setlocal
set "HERE=%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% "%HERE%rc1_preflight_kit.py" app %*
set RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %RC%
