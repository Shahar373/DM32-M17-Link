@echo off
setlocal
rem M17Link - Studio with the integrated offline simulation (simulated receivers, radios, positions).
call "%~dp0_m17apps_env.bat"
if errorlevel 1 (
  if not defined M17_NOPAUSE pause
  exit /b 9009
)
%M17_PY% "%M17_ROOT%tools\apps\m17link_apps.py" simulation %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if not defined M17_NOPAUSE pause
exit /b %RC%
