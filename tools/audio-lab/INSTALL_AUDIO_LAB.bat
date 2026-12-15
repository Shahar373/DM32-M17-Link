@echo off
rem SPDX-License-Identifier: MIT
rem M17Link audio lab (Phase 22A): create an isolated Python environment in .venv and install the lab.
rem Host only. Never touches a radio, serial port, SDR or microphone. Re-running is safe.
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && (py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12")
if not defined PY where py >nul 2>nul && (py -3 -c "import sys" >nul 2>nul && set "PY=py -3")
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo [ERROR 10] Python was not found. Install Python 3.12 x64 from python.org ^(tick "Add python.exe to PATH"^),
  echo            then run INSTALL_AUDIO_LAB.bat again.
  goto :fail
)
%PY% -c "import sys,struct; ok=sys.version_info>=(3,11) and struct.calcsize('P')==8; print('Python',sys.version.split()[0],struct.calcsize('P')*8,'bit'); sys.exit(0 if ok else 1)"
if errorlevel 1 (
  echo [ERROR 11] Python 3.11 or newer, 64-bit, is required ^(3.12 x64 recommended^).
  goto :fail
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating the isolated environment .venv ...
  %PY% -m venv .venv || (echo [ERROR 12] Could not create .venv & goto :fail)
)
set "VPY=.venv\Scripts\python.exe"
set "PIPARGS="
if exist "wheelhouse\" (
  echo Using the local wheelhouse folder ^(offline install^).
  set "PIPARGS=--no-index --find-links wheelhouse"
)
"%VPY%" -m pip install --disable-pip-version-check -q %PIPARGS% -r requirements.txt
if errorlevel 1 (
  echo [ERROR 13] Installing numpy and pycodec2 failed. Check the Internet connection, or copy a prepared
  echo            "wheelhouse" folder next to this file ^(see docs\phase22a\WINDOWS_GUIDE_HE.md^).
  goto :fail
)
"%VPY%" -m pip install --disable-pip-version-check -q %PIPARGS% -r requirements-optional.txt >nul 2>nul
if errorlevel 1 echo [note] Optional desktop audio ^(sounddevice^) not installed; the browser UI does not need it.
echo.
echo Dependency check:
"%VPY%" -m audiolab doctor
echo.
echo Self-test ^(offline, no microphone or speaker^):
"%VPY%" -m audiolab selftest
if errorlevel 1 (echo [ERROR 14] The self-test failed. See the lines marked FAIL above. & goto :fail)
echo.
echo Installed. Start the lab with START_AUDIO_LAB.bat
if not defined M17_NOPAUSE pause
exit /b 0
:fail
if not defined M17_NOPAUSE pause
exit /b 1
