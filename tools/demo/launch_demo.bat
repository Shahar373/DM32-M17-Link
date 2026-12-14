@echo off
rem SPDX-License-Identifier: MIT
rem Windows: start the Gateway, Station Map and Home Station demos together (OFFLINE, SIMULATED). See launch_demo.py.
setlocal
set "ROOT=%~dp0..\.."
set "PY=%PYTHON%"
if "%PY%"=="" if exist "%ROOT%\.venv\Scripts\python.exe" set "PY=%ROOT%\.venv\Scripts\python.exe"
if "%PY%"=="" set "PY=py -3"
%PY% "%ROOT%\tools\demo\launch_demo.py" %*
exit /b %ERRORLEVEL%
