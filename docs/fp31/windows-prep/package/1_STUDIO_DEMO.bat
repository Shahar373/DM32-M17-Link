@echo off
rem SPDX-License-Identifier: MIT
rem M17Link Studio with made-up radios. No serial port, no radio, no Internet. Its data: %LOCALAPPDATA%\M17Link\StudioDemo
start "" "%~dp0apps\M17LinkStudio\M17LinkStudio.exe" --demo
