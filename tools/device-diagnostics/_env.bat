@echo off
rem SPDX-License-Identifier: MIT
rem Shared by the launchers: the diagnostics tool's own virtual environment, or Python 3 to make one. Read only.
set "DD_DIR=%~dp0"
set "DD_PY=%DD_DIR%.venv\Scripts\python.exe"
if exist "%DD_PY%" goto :eof
set "DD_PY="
where py >nul 2>nul && (py -3.12 -c "import sys" >nul 2>nul && set "DD_PY=py -3.12")
if not defined DD_PY where py >nul 2>nul && (py -3 -c "import sys" >nul 2>nul && set "DD_PY=py -3")
if not defined DD_PY where python >nul 2>nul && (python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "DD_PY=python")
if not defined DD_PY (
  echo Python 3.10 or newer was not found. Install Python 3.12 x64 from https://www.python.org/downloads/windows/
  echo and tick "Add python.exe to PATH", then run INSTALL_DIAGNOSTICS.bat again.
  exit /b 9
)
echo Note: the tool's environment is not installed yet; using %DD_PY%. Run INSTALL_DIAGNOSTICS.bat once.
