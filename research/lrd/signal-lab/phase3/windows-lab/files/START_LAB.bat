@echo off
rem SPDX-License-Identifier: MIT
rem LRD signal lab. Opens in your browser, on this computer only (http://127.0.0.1:8732). Reads files; never opens a radio or an SDR.
rem   START_LAB.bat          the laboratory (or double-click)
rem   START_LAB.bat demo     synthetic recordings and a report from them
rem   START_LAB.bat check    is everything installed and does this computer compute the known results?
rem   START_LAB.bat file "C:\path\recording"    what a recording is and whether it can be used (or drop it on CHECK_RECORDING.bat)
rem The first run makes a Python environment in _work and fetches numpy and scipy. After that no internet is needed.
rem Without internet at all: put the numpy and scipy .whl files in a folder "wheels" beside this file.
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "OPENBLAS_NUM_THREADS=1"
set "V=_work\venv"
set "PYEXE=%~dp0%V%\Scripts\python.exe"
if not exist "%PYEXE%" goto make
"%PYEXE%" -c "pass" >nul 2>nul
if not errorlevel 1 goto packages
echo The Python environment in _work no longer works (was the folder moved, or Python removed?). Making it again...
rmdir /s /q "%V%"
:make
set "PY="
py -3 -c "pass" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto version
python -c "pass" >nul 2>nul
if not errorlevel 1 set "PY=python"
if not defined PY goto nopython
:version
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11) or sys.maxsize < 2**32)"
if errorlevel 1 goto nopython
echo Making the Python environment, once...
%PY% -m venv "%V%"
if errorlevel 1 goto failed
:packages
if exist "%V%\ready" goto run
set "FROM="
if exist "wheels" set "FROM=--no-index --find-links wheels"
"%PYEXE%" -m pip install --disable-pip-version-check %FROM% -r requirements.txt
if errorlevel 1 goto failed
echo ok> "%V%\ready"
:run
if "%~1"=="" goto serve
"%PYEXE%" app\lab.py %*
goto end
:serve
"%PYEXE%" app\lab.py serve
goto end
:nopython
echo.
echo A 64-bit Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
call :fail
goto end
:failed
echo.
echo That did not work. The lines above say why.
call :fail
:end
set "E=%ERRORLEVEL%"
if "%~1"=="" if not defined LRD_NO_PAUSE pause
endlocal & exit /b %E%
:fail
exit /b 1
