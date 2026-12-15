@echo off
setlocal
rem M17Link Station Map - one-time installation (Windows 10/11 x64, Python 3.12 x64).
rem Creates station_map\.venv and installs the three runtime packages (FastAPI, uvicorn, websockets).
rem Needs the internet once, unless a "wheels" folder made with "pip download" is next to this file.
cd /d "%~dp0"

set "PY="
py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
if not defined PY (
  python -c "import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 11) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3.12 x64 was not found.
  echo Install it from https://www.python.org/downloads/windows/ ^(tick "Add python.exe to PATH"^) and run this again.
  pause
  exit /b 1
)
echo Using: %PY%
%PY% -c "import struct, sys; print('Python', sys.version.split()[0], struct.calcsize('P') * 8, 'bit')"

if not exist ".venv\Scripts\python.exe" (
  echo Creating .venv ...
  %PY% -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --upgrade pip >nul 2>&1
if exist "wheels" (
  echo Installing from the local "wheels" folder ^(offline^) ...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-index --find-links wheels -r requirements.txt || goto :fail
) else (
  echo Installing runtime packages ...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto :fail
)

".venv\Scripts\python.exe" -m m17link_station_map check || goto :fail
".venv\Scripts\python.exe" -m m17link_station_map paths
echo.
echo Installed. Start the map with START_MAP.bat, or the simulated demo with START_MAP_DEMO.bat.
pause
exit /b 0

:fail
echo.
echo Installation FAILED. Read the messages above.
pause
exit /b 1
