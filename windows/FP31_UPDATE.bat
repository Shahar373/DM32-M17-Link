@echo off
rem SPDX-License-Identifier: MIT
rem M17Link FP3.1 firmware update window (Hebrew). Engineering messages in this console stay English.
rem Needs: Python 3.12, pip install -e host\sdk\python -e "updater[gui]", and M17LINK_RF_TOOL = RadioFoundry at a8941a69.
cd /d "%~dp0.."
py -3 -m m17link_updater gui %*
if errorlevel 1 pause
