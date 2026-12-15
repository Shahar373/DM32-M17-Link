@echo off
setlocal
rem M17Link - Isolated environment in %LOCALAPPDATA%\M17Link\venv-apps. No administrator rights.
rem Offline: put a "wheels" folder (pip download) in the repository folder first.
call "%~dp0_m17apps_env.bat"
if errorlevel 1 (
  if not defined M17_NOPAUSE pause
  exit /b 9009
)
%M17_PY% "%M17_ROOT%tools\apps\m17link_apps.py" install %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if not defined M17_NOPAUSE pause
exit /b %RC%
