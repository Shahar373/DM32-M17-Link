@echo off
rem SPDX-License-Identifier: MIT
rem Phase 22B: open the offline screen gallery and the blinded Hebrew listening test in the default browser.
setlocal
cd /d "%~dp0\..\..\docs\development\ui-previews\phase22b"
if not exist index.html (
  echo The gallery is missing. Run: .venv\Scripts\python.exe scripts\make_phase22b_gallery.py
  if not defined M17_NOPAUSE pause
  exit /b 1
)
start "" "index.html"
if exist "listening-test\index.html" start "" "listening-test\index.html"
