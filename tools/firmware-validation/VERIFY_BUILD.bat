@echo off
rem SPDX-License-Identifier: MIT
rem Checks an image files SHA-256 against the recorded builds. Drag the .bin onto this file, or type its path.
rem It reads the file only; it never flashes.
setlocal
call "%~dp0_env.bat" || (pause & exit /b 9)
set "IMG=%~1"
if not defined IMG set /p "IMG=Path of the .bin image: "
set /p "PROF=Expected profile (Enter to skip, for example m17link-lean): "
if defined PROF (%FWV_PY% "%~dp0fwval.py" verify-image "%IMG%" --profile "%PROF%") else (%FWV_PY% "%~dp0fwval.py" verify-image "%IMG%")
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
