@echo off
rem SPDX-License-Identifier: MIT
rem Start M17Link Studio from the kit (Python 3.12 x64, PySide6). Studio opens in simulation; choosing the radio's
rem COM port is the operator's step. Close Studio before running A_identify, B_ or C_ (one program per port).
setlocal
set PYTHONPATH=%~dp0..\sdk\python;%~dp0..\studio
py -3.12 -m m17link_studio %*
endlocal
