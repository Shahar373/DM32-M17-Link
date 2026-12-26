@echo off
setlocal
rem M17Link Studio (FP3.1) from a source checkout, for developers. Users install M17LinkStudio-Setup.exe instead.
rem Needs the screens built once: python tools\windows\studio\build.py (or npx vite build, see docs\fp31\s2).
call "%~dp0_m17apps_env.bat"
if errorlevel 1 (
  if not defined M17_NOPAUSE pause
  exit /b 9009
)
%M17_PY% "%M17_ROOT%tools\apps\m17link_apps.py" radio-manager %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if not defined M17_NOPAUSE pause
exit /b %RC%
