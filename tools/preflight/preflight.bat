@echo off
rem M17Link preflight: offline GO / NO-GO. Reads files only; never flashes, never transmits.
rem Default places: C:\dm32\backup, C:\dm32\stock\DM32_NRF_049_20251017.bin. Report: preflight_report.json
setlocal
set HERE=%~dp0
set REL=%HERE%..
set KIT=
if exist C:\dm32\DM32-Trunking set KIT=--trunking-kit C:\dm32\DM32-Trunking
py -3 "%HERE%m17link_preflight.py" --release "%REL%" %KIT% --json "%REL%\preflight_report.json" %*
if errorlevel 1 (echo. & echo NO-GO: fix the items above. Nothing was written to the radio.) else (echo. & echo GO for the next operator gate. This is not an install approval.)
endlocal
