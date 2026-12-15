@echo off
setlocal
rem M17Link Station Map - run the automated tests (installs pytest and httpx into .venv on first use).
rem Writes test-results.txt next to this file. Needs no radio, no network service and no browser.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run INSTALL_MAP.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import pytest, httpx" >nul 2>&1
if errorlevel 1 (
  echo Installing pytest and httpx ...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check "pytest>=7" "httpx>=0.27" || goto :fail
)
".venv\Scripts\python.exe" -m m17link_station_map check || goto :fail
".venv\Scripts\python.exe" -m pytest "..\tests\station_map" -q -p no:cacheprovider > test-results.txt 2>&1
set RC=%ERRORLEVEL%
type test-results.txt
echo.
if "%RC%"=="0" (echo ALL TESTS PASSED) else (echo TESTS FAILED - see test-results.txt)
pause
exit /b %RC%

:fail
echo FAILED
pause
exit /b 1
