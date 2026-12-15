@echo off
rem SPDX-License-Identifier: MIT
rem Shared by the M17Link application launchers (Phase 16.2F): finds Python 3.12 x64 and a UTF-8 console.
rem Nothing here transmits, flashes or changes a radio, opens a serial port or needs administrator rights.
set "M17_ROOT=%~dp0..\"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul
set "M17_PY="
py -3.12 -c "import struct,sys; assert struct.calcsize('P')==8" >nul 2>&1 && set "M17_PY=py -3.12"
if not defined M17_PY py -3 -c "import struct,sys; assert sys.version_info>=(3,11) and struct.calcsize('P')==8" >nul 2>&1 && set "M17_PY=py -3"
if not defined M17_PY python -c "import struct,sys; assert sys.version_info>=(3,11) and struct.calcsize('P')==8" >nul 2>&1 && set "M17_PY=python"
if not defined M17_PY (
  echo Python 3.12 64-bit was not found. Install it from python.org ^("Install for me only" needs no
  echo administrator rights^), tick "Add python.exe to PATH", keep the "py launcher" option, then run INSTALL.bat.
  exit /b 9009
)
exit /b 0
