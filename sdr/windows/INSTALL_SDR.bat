@echo off
rem SPDX-License-Identifier: MIT
rem Creates a private Python environment (.venv-sdr) with numpy for the SDR receiver. Needs internet once.
setlocal
set "HERE=%~dp0"
if exist "%HERE%sdk\python\m17link\core.py" (set "ROOT=%HERE%") else (set "ROOT=%HERE%..\..\")
if exist "%HERE%requirements-sdr.txt" (set "REQ=%HERE%requirements-sdr.txt") else (set "REQ=%HERE%..\requirements.txt")
set "PYL="
py -3.12 -c "import sys" >nul 2>&1 && set "PYL=py -3.12"
if not defined PYL py -3 -c "import sys; assert sys.version_info >= (3, 11)" >nul 2>&1 && set "PYL=py -3"
if not defined PYL (
  echo Python 3.11 or newer was not found. Install Python 3.12 64-bit from python.org first.
  goto :fail
)
%PYL% -m venv "%ROOT%.venv-sdr" || goto :fail
"%ROOT%.venv-sdr\Scripts\python.exe" -m pip install --upgrade pip || goto :fail
"%ROOT%.venv-sdr\Scripts\python.exe" -m pip install -r "%REQ%" || goto :fail
echo.
echo Done. Next: TEST_OFFLINE.bat, then CHECK_SDR.bat.
if not defined M17_NOPAUSE pause
exit /b 0
:fail
echo INSTALL FAILED (see the message above).
if not defined M17_NOPAUSE pause
exit /b 1
