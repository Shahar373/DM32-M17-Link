@echo off
rem M17Link FP3 kit: starts FP3.ps1 with Windows PowerShell, for this one run only. Example: FP3.bat identify --radio B
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0FP3.ps1" %*
exit /b %ERRORLEVEL%
