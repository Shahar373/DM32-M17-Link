@echo off
rem SPDX-License-Identifier: MIT
rem Kept for older instructions: the same as START_SDRPLAY_RX.bat, which works with an RSP1A or an RSP1B
rem (whichever SDRconnect has active). It does not insist on an RSP1B.
call "%~dp0START_SDRPLAY_RX.bat" %*
