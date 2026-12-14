@echo off
setlocal
rem M17Link Station Map - start the map (real data only, no simulation) and open the browser.
rem The map listens on http://127.0.0.1:8417/ only. Close this window (or press Ctrl+C) to stop it.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run INSTALL_MAP.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m m17link_station_map serve --open %*
if errorlevel 1 pause
