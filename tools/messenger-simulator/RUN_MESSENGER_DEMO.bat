@echo off
rem SPDX-License-Identifier: MIT
rem Phase 19A messenger demo (SIMULATION, synthetic messages). Opens no device and transmits nothing.
rem With WSL (Windows Subsystem for Linux) and a prepared tree it runs the radio's own UI code in the host simulator:
rem   RUN_MESSENGER_DEMO.bat                 the scenario list, then asks for one
rem   RUN_MESSENGER_DEMO.bat five he         scenario "five" in Hebrew
rem   RUN_MESSENGER_DEMO.bat gallery         rebuilds the 24-screen gallery
rem Without WSL it opens the gallery already in the repository (docs\development\ui-previews\phase19a\index.html).
setlocal
set "HERE=%~dp0"
set "GALLERY=%HERE%..\..\docs\development\ui-previews\phase19a\index.html"
where wsl >nul 2>nul
if errorlevel 1 goto :offline
for /f "delims=" %%p in ('wsl wslpath -a "%HERE%messenger_sim.py"') do set "SIMPY=%%p"
if "%~1"=="gallery" (
  wsl python3 "%SIMPY%" gallery
  goto :open
)
if "%~1"=="" (
  wsl python3 "%SIMPY%" list
  set /p SCEN=Scenario:
  set /p LNG=Language [en/he]:
) else (
  set "SCEN=%~1"
  set "LNG=%~2"
)
if "%LNG%"=="" set "LNG=en"
wsl python3 "%SIMPY%" demo %SCEN% --lang %LNG%
if errorlevel 1 (
  echo The demo did not run. Prepare the tree once in WSL: firmware/scripts/fetch_radiofoundry.sh,
  echo firmware/scripts/fetch_toolchain.sh and firmware/scripts/build_profiles.sh m17link-lean
  echo ^(see docs\phase19a\HANDOFF.md^). Opening the gallery instead.
  goto :offline
)
echo The screen is in firmware\_work\messenger-demo\.
start "" "%HERE%..\..\firmware\_work\messenger-demo\%SCEN%-%LNG%.png"
goto :end
:offline
echo WSL is not available: opening the prebuilt gallery (SIMULATION screenshots).
:open
start "" "%GALLERY%"
:end
pause
