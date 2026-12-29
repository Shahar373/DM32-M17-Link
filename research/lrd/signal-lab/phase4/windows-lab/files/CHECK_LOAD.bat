@echo off
rem SPDX-License-Identifier: MIT
rem How busy was the radio's processor? CHECK_LOAD.bat BEFORE.txt AFTER.txt: two texts that somebody else saved from a radio (docs\TIMING_FORM.txt).
rem It reads the two files. It opens no radio. No arguments: the made-up example, to see how the answer looks.
setlocal
set "PYEXE=%~dp0_work\venv\Scripts\python.exe"
set "R=2"
if not exist "%PYEXE%" goto first
if "%~2"=="" goto example
"%PYEXE%" "%~dp0app\lrd_times.py" "%~1" "%~2"
set "R=%ERRORLEVEL%"
goto end
:example
echo EXAMPLE, SYNTHETIC: these two files were made up. Nothing was measured on a radio.
"%PYEXE%" "%~dp0app\lrd_times.py" "%~dp0docs\load-example-SYNTHETIC-before.txt" "%~dp0docs\load-example-SYNTHETIC-after.txt"
set "R=%ERRORLEVEL%"
goto end
:first
echo Start START_LAB.bat once first: it sets up Python for this folder.
:end
if not defined LRD_NO_PAUSE pause
exit /b %R%
