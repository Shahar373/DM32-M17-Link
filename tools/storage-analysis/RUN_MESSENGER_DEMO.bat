@echo off
rem M17Link Phase 18B messenger persistence demo (SIMULATION on a synthetic flash image; no radio).
rem Needs a C compiler (gcc from MSYS2 or w64devkit, or MSVC). Writes into build\storage-demo next to the repository.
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
%PY% "%HERE%run_messenger_demo.py" %*
if errorlevel 1 (
  echo The demo did not pass. Read the message above.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
if not defined M17_NOPAUSE pause
