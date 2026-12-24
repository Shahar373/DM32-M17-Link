@echo off
rem SPDX-License-Identifier: MIT
rem M17Link Audio Lab: one double click. The first run makes a private Python environment, downloads a small C compiler (pip) and the
rem pinned codec sources, and compiles them on this computer. No radio, serial port or administrator rights. Nothing is uploaded.
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not defined M17LAB_HOME set "M17LAB_HOME=%LOCALAPPDATA%\M17LinkAudioLab"
set "VPY=%M17LAB_HOME%\venv\Scripts\python.exe"
if exist "%M17LAB_HOME%\ready.txt" if exist "%VPY%" goto :run
set "PY="
py -3 -c "import sys,struct; sys.exit(sys.version_info<(3,10) or struct.calcsize('P')!=8)" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys,struct; sys.exit(sys.version_info<(3,10) or struct.calcsize('P')!=8)" >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3.10 or newer, 64-bit, was not found. Install it from https://www.python.org/downloads/
  echo Tick "Add python.exe to PATH" in the installer, then double-click START_AUDIO_LAB.bat again.
  goto :fail
)
echo First run: installing numpy and a C compiler ^(about 85 MB^) into "%M17LAB_HOME%" ...
%PY% -m venv "%M17LAB_HOME%\venv" || goto :fail
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail
echo ok> "%M17LAB_HOME%\ready.txt"
:run
"%VPY%" -m s5lab %*
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo The lab did not start. The lines above say why.
if not defined M17_NOPAUSE pause
exit /b 1
