@echo off
rem SPDX-License-Identifier: MIT
rem LRD signal lab: opens the laboratory in your browser, on this computer only (http://127.0.0.1:8732).
rem First run: makes its own Python environment in _work and fetches numpy and scipy. After that no internet is needed.
rem   START_LAB.bat          the laboratory
rem   START_LAB.bat demo     synthetic recordings and a report from them
rem   START_LAB.bat test     the tests (fetches pytest once)
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "V=_work\venv"
if exist "%V%\Scripts\python.exe" goto packages
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto nopython
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" || goto nopython
echo Making the Python environment, once...
%PY% -m venv "%V%" || goto failed
:packages
if exist "%V%\ready" goto run
"%V%\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto failed
echo ok> "%V%\ready"
:run
if /i "%~1"=="test" goto test
if /i "%~1"=="demo" goto demo
"%V%\Scripts\python.exe" -m lrdlab serve %*
goto end
:demo
"%V%\Scripts\python.exe" -m lrdlab demo || goto failed
start "" "reports\demo.html"
goto end
:test
"%V%\Scripts\python.exe" -m pip install --disable-pip-version-check pytest || goto failed
"%V%\Scripts\python.exe" -m pytest -q tests
goto end
:nopython
echo.
echo Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
goto end
:failed
echo.
echo That did not work. The lines above say why.
:end
if "%~1"=="" pause
endlocal
