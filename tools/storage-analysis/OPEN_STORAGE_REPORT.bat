@echo off
rem M17Link storage tools (Phase 18B): open the latest report in the default browser (offline file).
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
set "HERE=%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3 was not found. Run INSTALL_STORAGE_TOOLS.bat first.
  if not defined M17_NOPAUSE pause
  exit /b 9
)
%PY% "%HERE%storage_tools.py" open
if errorlevel 1 if not defined M17_NOPAUSE pause
