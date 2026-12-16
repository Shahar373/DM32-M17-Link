@echo off
rem SPDX-License-Identifier: MIT
rem Phase 22B: build the blinded listening test from YOUR recordings (WAV files), locally.
rem Drop a folder of WAV files on this file, or put them in listening-input\ next to it.
rem The result goes to listening-local\ (never committed, never uploaded) and opens in the browser.
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The lab is not installed yet. Run INSTALL_AUDIO_LAB.bat first.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
set "IN=%~1"
if "%IN%"=="" set "IN=%~dp0listening-input"
if not exist "%IN%" (
  mkdir "%IN%"
  echo Put your WAV recordings in "%IN%" and run this again.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\make_listening_test.py --in "%IN%"
if errorlevel 1 (
  if not defined M17_NOPAUSE pause
  exit /b 1
)
start "" "listening-local\index.html"
