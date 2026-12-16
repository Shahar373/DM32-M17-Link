@echo off
rem M17Link storage tools (Phase 25.1): the FULL Phase 18B endurance campaign, SIMULATION on synthetic flash in
rem RAM. Touches no backup, no radio and no device. Needs Python 3, CMake and MinGW-w64 GCC in PATH (MSVC NOT VERIFIED).
rem Output: build\storage-endurance\<time>\ (endurance.log, endurance.json, summary.json). Exit 0 PASS, 1 FAIL, 3 INCOMPLETE.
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
%PY% "%HERE%run_endurance.py" %*
set RC=%ERRORLEVEL%
if not defined M17_NOPAUSE pause
exit /b %RC%
