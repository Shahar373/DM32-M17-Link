@echo off
setlocal
rem M17Link Station Map - start with the SIMULATED network (1 stationary + 5 moving synthetic stations).
rem Simulated stations are marked SIMULATION everywhere. Other scenarios: pass --scenario edge-cases, ten,
rem fifty, hundred or five-hundred, e.g.  START_MAP_DEMO.bat --scenario hundred
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run INSTALL_MAP.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m m17link_station_map demo %*
if errorlevel 1 pause
