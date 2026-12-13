@echo off
rem SPDX-License-Identifier: MIT
rem Phase 9: pack the results folder and the kit's own check into one zip to send back. Reads files only.
setlocal
set HERE=%~dp0
py -3.12 "%HERE%kit_check.py" --json "%HERE%..\results\kit_check.json"
powershell -NoProfile -Command "Compress-Archive -Force -Path '%HERE%..\results\*' -DestinationPath '%HERE%..\phase9_results.zip'"
echo Send %HERE%..\phase9_results.zip
endlocal
