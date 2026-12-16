@echo off
rem M17Link storage tools (Phase 18B): checks what the tools need. Installs NOTHING by itself
rem and never contacts a radio. The tools use only the Python standard library.
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
set "HERE=%~dp0"
echo M17Link storage tools - setup check (read-only tools; nothing is uploaded)
echo.
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo [ ] Python 3: NOT FOUND
  echo     Install Python 3.9 or newer from https://www.python.org/downloads/windows/
  echo     and tick "Add python.exe to PATH" in the installer. Then run this file again.
  if not defined M17_NOPAUSE pause
  exit /b 9
)
%PY% -c "import sys; assert sys.version_info >= (3, 8), sys.version; print('[x] Python', sys.version.split()[0])" || (
  echo [ ] Python is older than 3.8. Install a newer one from https://www.python.org/downloads/windows/
  if not defined M17_NOPAUSE pause
  exit /b 9
)
%PY% -c "import tkinter; print('[x] tkinter (the small window) is available')" 2>nul || echo [ ] tkinter missing: the window will not open; the BAT files still work.
where gcc >nul 2>nul && (echo [x] gcc found: the messenger demo can be built) || (
  where cl >nul 2>nul && (echo [x] MSVC cl found: the messenger demo can be built) || (
    echo [ ] No C compiler: optional. Only RUN_MESSENGER_DEMO.bat needs one ^(MSYS2 or w64devkit gcc^).
  )
)
echo.
%PY% "%HERE%storage_tools.py" selftest
if errorlevel 1 (
  echo The self-test failed. Send the text above to the developers.
  if not defined M17_NOPAUSE pause
  exit /b 1
)
echo.
echo Ready. Next: ANALYZE_BACKUP.bat or COMPARE_BACKUPS.bat
if not defined M17_NOPAUSE pause
