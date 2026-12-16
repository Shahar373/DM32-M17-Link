@echo off
rem SPDX-License-Identifier: MIT
rem Creates the diagnostics tool's own virtual environment (.venv next to this file) and installs pyserial and pytest.
rem It installs nothing system-wide and never contacts the radio.
setlocal
call "%~dp0_env.bat" || goto :fail
if exist "%~dp0.venv\Scripts\python.exe" goto :deps
echo Creating "%~dp0.venv" ...
%DD_PY% -m venv "%~dp0.venv" || goto :fail
:deps
"%~dp0.venv\Scripts\python.exe" -m pip install --upgrade pip >nul
"%~dp0.venv\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt" || goto :fail
"%~dp0.venv\Scripts\python.exe" "%~dp0devdiag.py" check
echo.
echo Installed. Next: START_DIAGNOSTICS_DEMO.bat (no radio needed)
if not defined M17_NOPAUSE pause
exit /b 0
:fail
echo INSTALL FAILED. Check the internet connection and that Python 3.12 x64 is installed, then try again.
if not defined M17_NOPAUSE pause
exit /b 1
