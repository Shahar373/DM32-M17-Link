@echo off
rem M17Link storage tools (Phase 18B): compare TWO reads of the same radio, read-only, offline.
rem   COMPARE_BACKUPS.bat "C:\Radio"                      uses C:\Radio\read1\q128.bin and C:\Radio\read2\q128.bin
rem   COMPARE_BACKUPS.bat "C:\Radio\read1\q128.bin" "C:\Radio\read2\q128.bin"
rem You can also drag the folder (or the two files) onto this file.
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
if not "%~1"=="" goto :args
%PY% "%HERE%storage_tools.py" gui
exit /b
:args
if "%~2"=="" (
  %PY% "%HERE%storage_tools.py" compare --folder "%~1"
) else (
  %PY% "%HERE%storage_tools.py" compare "%~1" "%~2"
)
if errorlevel 1 (
  echo The comparison did not finish. Read the message above.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
if not defined M17_NO_OPEN %PY% "%HERE%storage_tools.py" open
if not defined M17_NOPAUSE pause
