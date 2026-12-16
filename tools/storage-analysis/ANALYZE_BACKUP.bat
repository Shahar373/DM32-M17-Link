@echo off
rem M17Link storage tools (Phase 18B): analyse ONE backup, or compare TWO, read-only, offline.
rem   ANALYZE_BACKUP.bat "C:\Radio\read1\q128.bin"                  one backup
rem   ANALYZE_BACKUP.bat "C:\Radio\read1\q128.bin" "C:\Radio\read2\q128.bin"   two backups (as COMPARE_BACKUPS.bat)
rem Drag a file onto this one. Double-clicked with no file, a window opens to choose one.
rem The report goes next to the (first) backup: ...\m17link-storage-report\report.html
rem This file replaces the Phase 18A analyze_backup.bat (Windows treats both names as one file).
rem Exit codes: 0 ok, 1 the analysis failed, 2 no file given (scripted, M17_NOPAUSE set), 9 Python missing.
rem Flat goto structure on purpose: no non-ASCII text and no errorlevel expansion inside ( ) blocks.
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
set "HERE=%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto :nopython
if "%~1"=="" goto :nofile
set "OUT=%~dp1m17link-storage-report"
if not "%~2"=="" goto :compare
%PY% "%HERE%storage_tools.py" analyze "%~1" --out "%OUT%"
if errorlevel 1 goto :failed
goto :done

:compare
%PY% "%HERE%storage_tools.py" compare "%~1" "%~2" --out "%OUT%"
if errorlevel 1 goto :failed
goto :done

:done
if not defined M17_NO_OPEN start "" "%OUT%\report.html"
if not defined M17_NOPAUSE pause
exit /b 0

:nofile
if defined M17_NOPAUSE goto :nofile_scripted
%PY% "%HERE%storage_tools.py" gui
exit /b

:nofile_scripted
echo Drag a backup file onto ANALYZE_BACKUP.bat, or give its path.
echo גררו קובץ גיבוי אל הקובץ הזה, או כתבו את הנתיב שלו.
exit /b 2

:failed
echo The analysis did not finish. Read the message above.
echo הניתוח לא הסתיים.
if not defined M17_NOPAUSE pause
exit /b 1

:nopython
echo Python 3 was not found. Run INSTALL_STORAGE_TOOLS.bat first.
if not defined M17_NOPAUSE pause
exit /b 9
