@echo off
rem SPDX-License-Identifier: MIT
rem Phase 22C: what the radio's Audio Test would play back, for each mode, from a WAV file or a synthetic voice.
rem Local only: no radio, no microphone, nothing transmitted. Drag a WAV file onto this file, or double-click it for
rem the synthetic voice. The results open in a folder: one WAV per mode and a report.
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The lab is not installed yet. Run INSTALL_AUDIO_LAB.bat first.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
set "OUT=%~dp0results\atest"
if "%~1"=="" (
  ".venv\Scripts\python.exe" -m audiolab atest --out "%OUT%"
) else (
  ".venv\Scripts\python.exe" -m audiolab atest "%~1" --out "%OUT%"
)
if errorlevel 1 (
  if not defined M17_NOPAUSE pause
  exit /b 1
)
if not defined M17_NOPAUSE start "" explorer "%OUT%"
if not defined M17_NOPAUSE pause
