@echo off
setlocal
rem M17Link Station Map - open the data folder (database, config.json, ingest_token, maps\ for .mbtiles files).
rem Default: %LOCALAPPDATA%\M17Link\StationMap (or the folder in the M17LINK_MAP_DATA variable).
set "D=%M17LINK_MAP_DATA%"
if not defined D set "D=%LOCALAPPDATA%\M17Link\StationMap"
if not exist "%D%\maps" mkdir "%D%\maps"
echo %D%
start "" explorer "%D%"
