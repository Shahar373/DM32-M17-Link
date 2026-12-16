@echo off
rem M17Link storage tools (Phase 18B): self-test on SYNTHETIC images only, then the messenger demo if a
rem C compiler is present. Touches no backup and no radio.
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
%PY% "%HERE%storage_tools.py" selftest || set FAILED=1
set "HAVECC="
where gcc >nul 2>nul && set HAVECC=1
where cl >nul 2>nul && set HAVECC=1
if defined HAVECC (
  %PY% "%HERE%run_messenger_demo.py" --quick || set FAILED=1
) else (
  echo No C compiler: the messenger demo was skipped ^(optional^).
)
if defined FAILED (
  echo SOME TESTS FAILED
  if not defined M17_NOPAUSE pause
  exit /b 1
)
echo ALL STORAGE TOOL TESTS PASSED
if not defined M17_NOPAUSE pause
