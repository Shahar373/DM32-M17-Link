@echo off
rem SPDX-License-Identifier: MIT
rem Shared by the M17Link SDR receiver launchers: finds Python, sets PYTHONPATH and a UTF-8 console.
rem Works from the Windows package (this file beside sdk\ and sdr\) and from a git checkout (sdr\windows\).
rem Nothing here transmits, flashes or changes a radio. No administrator rights are needed.
set "M17_HERE=%~dp0"
if exist "%M17_HERE%sdk\python\m17link\core.py" (
  set "M17_ROOT=%M17_HERE%"
  set "PYTHONPATH=%M17_HERE%sdk\python;%M17_HERE%sdr"
) else (
  set "M17_ROOT=%M17_HERE%..\..\"
  set "PYTHONPATH=%M17_HERE%..\..\host\sdk\python;%M17_HERE%.."
)
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul
set "M17_PY="
if exist "%M17_ROOT%.venv-sdr\Scripts\python.exe" set "M17_PY="%M17_ROOT%.venv-sdr\Scripts\python.exe""
if not defined M17_PY py -3.12 -c "import sys" >nul 2>&1 && set "M17_PY=py -3.12"
if not defined M17_PY py -3 -c "import sys; assert sys.version_info >= (3, 11)" >nul 2>&1 && set "M17_PY=py -3"
if not defined M17_PY python -c "import sys; assert sys.version_info >= (3, 11)" >nul 2>&1 && set "M17_PY=python"
if not defined M17_PY (
  echo Python 3.11 or newer was not found. Install Python 3.12 64-bit from python.org,
  echo tick "Add python.exe to PATH" and keep the "py launcher" option, then run INSTALL_SDR.bat.
  exit /b 9009
)
exit /b 0
