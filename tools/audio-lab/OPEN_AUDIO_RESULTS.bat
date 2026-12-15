@echo off
rem SPDX-License-Identifier: MIT
rem Open the folder that holds exported WAV files and reports.
cd /d "%~dp0"
if not exist "results\" mkdir "results"
start "" explorer "%~dp0results"
