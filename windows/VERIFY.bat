@echo off
setlocal
rem M17Link - What is installed and what is missing. Changes nothing.
call "%~dp0_m17apps_env.bat"
if errorlevel 1 (
  if not defined M17_NOPAUSE pause
  exit /b 9009
)
%M17_PY% "%M17_ROOT%tools\apps\m17link_apps.py" verify %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if not defined M17_NOPAUSE pause
exit /b %RC%
