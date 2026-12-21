@echo off
rem M17Link FP2 offline kit: merge YOUR stock codec into a copy of the image, on this PC only
rem Works on files only. It never opens a serial port, never flashes and never transmits.
setlocal
set "HERE=%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% "%HERE%fp2_kit.py" merge %*
set RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %RC%
