@echo off
rem SPDX-License-Identifier: MIT
rem Offline tests of the audio lab: self-test, then the full pytest suite when pytest is available.
rem Never opens a microphone, a speaker, a radio or the network (AUDIOLAB_NO_DEVICES=1).
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "AUDIOLAB_NO_DEVICES=1"
set "AUDIOLAB_NO_GUI=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run INSTALL_AUDIO_LAB.bat first.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
".venv\Scripts\python.exe" -m audiolab selftest || goto :fail
set "PIPARGS="
if exist "wheelhouse\" set "PIPARGS=--no-index --find-links wheelhouse"
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q %PIPARGS% pytest >nul 2>nul
".venv\Scripts\python.exe" -m pytest -q "..\..\tests\audio-lab" || goto :fail
echo ALL AUDIO LAB TESTS PASSED
if not defined M17_NOPAUSE pause
exit /b 0
:fail
echo SOME TESTS FAILED
if not defined M17_NOPAUSE pause
exit /b 1
