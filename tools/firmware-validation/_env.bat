@echo off
rem SPDX-License-Identifier: MIT
rem Shared by the launchers: finds the toolkit's virtual environment, or Python 3 to make one. Read only.
set "FWV_DIR=%~dp0"
set "FWV_VENV=%FWV_DIR%.venv"
set "FWV_PY=%FWV_VENV%\Scripts\python.exe"
if exist "%FWV_PY%" goto :eof
set "FWV_PY="
where py >nul 2>nul && (py -3.12 -c "import sys" >nul 2>nul && set "FWV_PY=py -3.12")
if not defined FWV_PY where py >nul 2>nul && (py -3 -c "import sys" >nul 2>nul && set "FWV_PY=py -3")
if not defined FWV_PY where python >nul 2>nul && (python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "FWV_PY=python")
if not defined FWV_PY (
  echo Python 3.10 or newer was not found. Install Python 3.12 x64 from https://www.python.org/downloads/windows/
  echo and tick "Add python.exe to PATH", then run INSTALL.bat again.
  exit /b 9
)
echo Note: the toolkit's environment is not installed yet; using %FWV_PY%. Run INSTALL.bat once.
