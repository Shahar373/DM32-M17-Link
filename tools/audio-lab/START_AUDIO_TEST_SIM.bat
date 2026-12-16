@echo off
rem SPDX-License-Identifier: MIT
rem Phase 22B: start the local audio lab and open the Audio Test (self-listen) simulator. Local only, no radio.
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The lab is not installed yet. Run INSTALL_AUDIO_LAB.bat first.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
echo Close this window to stop the simulator.
".venv\Scripts\python.exe" -m audiolab serve --page selflisten %*
if errorlevel 1 if not defined M17_NOPAUSE pause
