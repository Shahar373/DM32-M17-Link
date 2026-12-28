@echo off
rem LRD laboratory kit. Started alone it only shows where things stand. Example: LRD.bat verify
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0LRD.ps1" %*
set code=%ERRORLEVEL%
if "%~1"=="" pause
exit /b %code%
