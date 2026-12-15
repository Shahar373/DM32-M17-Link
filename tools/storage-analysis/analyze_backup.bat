@echo off
rem M17Link offline backup analyzer (Phase 18A), Windows launcher. Read-only; nothing is uploaded.
rem Drag a backup file (q128.bin or progmem.bin) onto this file, or run:
rem   analyze_backup.bat "C:\path\q128.bin" ["C:\path\other.bin"]
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
set "HERE=%~dp0"
if "%~1"=="" (
  echo Drag a backup file onto analyze_backup.bat, or give its path.
  echo גררו קובץ גיבוי אל הקובץ הזה, או כתבו את הנתיב שלו.
  if not defined M17_NOPAUSE pause
  exit /b 2
)
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
set "OUT=%~dp1m17link-storage-report"
if "%~2"=="" (
  %PY% "%HERE%analyze_backup.py" "%~1" --out "%OUT%"
) else (
  %PY% "%HERE%analyze_backup.py" "%~1" "%~2" --out "%OUT%"
)
if errorlevel 1 (
  echo The analysis did not finish. / הניתוח לא הסתיים.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
if not defined M17_NO_OPEN start "" "%OUT%\report.html"
if not defined M17_NOPAUSE pause
