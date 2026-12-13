@echo off
rem SPDX-License-Identifier: MIT
rem Phase 9 offline validation: Python, packages, file hashes, SDK self-test against the simulator. No radio.
py -3.12 "%~dp0kit_check.py" %*
