@echo off
rem SPDX-License-Identifier: MIT
rem Drop a DM32 capture folder (or its capture.json) or an SDR recording on this file: it says what it is and whether the laboratory can use it.
if "%~1"=="" goto how
call "%~dp0START_LAB.bat" file "%~1"
set "R=%ERRORLEVEL%"
goto end
:how
set "R=2"
echo Drop a capture folder or an IQ recording on this file.
:end
if not defined LRD_NO_PAUSE pause
exit /b %R%
