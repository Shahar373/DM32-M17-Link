@echo off
rem M17Link storage tools (Phase 18B): analyse ONE backup, read-only, offline.
rem Drag q128.bin onto this file, or run:  ANALYZE_BACKUP.bat "C:\Radio\read1\q128.bin"
rem With no file, a window opens to choose one. The report goes to %USERPROFILE%\M17Link-storage-reports\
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
if "%~1"=="" (
  %PY% "%HERE%storage_tools.py" gui
  exit /b %errorlevel%
)
%PY% "%HERE%storage_tools.py" analyze "%~1"
if errorlevel 1 (
  echo The analysis did not finish. Read the message above.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
if not defined M17_NO_OPEN %PY% "%HERE%storage_tools.py" open
if not defined M17_NOPAUSE pause
