# Station Map screenshots (Phase 13A)

Real screenshots of the running application, taken by `tools/station_map/ui_check.js` (headless Chromium,
device scale 2) on Linux 6.18.44-fc-v1607 x64, 4 CPUs, 2026-12-14T20:23 UTC.
All stations are simulated (`SIM-…`) around a synthetic desert point; no real operator data. Base map: the bundled
Natural Earth demonstration map (public domain).

Open [`gallery.html`](gallery.html) (self-contained, works offline) or [`gallery.pdf`](gallery.pdf).

| File | Shows |
|---|---|
| [`01-main-map.png`](01-main-map.png) | Main map, dark theme, English: 1 stationary and 5 moving simulated stations with trails |
| [`02-five-moving-stations.png`](02-five-moving-stations.png) | The five moving stations with heading arrows, labels and trails |
| [`03-hebrew-rtl.png`](03-hebrew-rtl.png) | Hebrew, right-to-left layout: list on the right, details on the left; callsigns and coordinates stay left-to-right |
| [`04-english-light-legend.png`](04-english-light-legend.png) | English, light theme, with the legend of position states (thresholds as configured) |
| [`05-mobile.png`](05-mobile.png) | Mobile (Pixel 7 emulation): map first, station list behind the menu button |
| [`06-selected-station.png`](06-selected-station.png) | Selected station: details panel with last heard, position received, fix time, receivers, link quality |
| [`07-station-history.png`](07-station-history.png) | Moving station selected: its stored history track (simulated data) |
| [`08-offline-maps-settings.png`](08-offline-maps-settings.png) | Settings: offline MBTiles maps with coverage, zoom range, tile count and attribution; import and rescan |
| [`08b-offline-map-detail.png`](08b-offline-map-detail.png) | Bundled offline demo map (Natural Earth, public domain) at zoom 10, light theme, no internet |
| [`09-replay-timeline.png`](09-replay-timeline.png) | Replay: timeline with event density, play/pause, speed, jump; the map shows the stations at the cursor time |
| [`10-distance-measurement.png`](10-distance-measurement.png) | Ruler between two stations: geodesic distance (WGS-84) and initial bearing, great-circle line |
| [`11-100-stations.png`](11-100-stations.png) | 100 simulated stations, clustered by area (clusters coloured by their freshest member) |
| [`12-500-stations.png`](12-500-stations.png) | 500 simulated stations, clustered by area (clusters coloured by their freshest member) |
| [`13-edge-cases.png`](13-edge-cases.png) | Edge-case scenario (thresholds shortened to 5 s / 12 s / 22 s for the picture): current, stale, old, no-fix and sharing-disabled stations, each drawn differently |

Browser checks in the same run (`ui-metrics.json`):

- PASS demo: one marker per station
- PASS English is left-to-right
- PASS demo has 1 stationary and 5 moving stations
- PASS replay mode opens on stored history
- PASS demo: no page errors
- PASS Hebrew is right-to-left
- PASS Hebrew: no page errors
- PASS mobile: no horizontal overflow
- PASS edge-cases: one marker per station
- PASS edge cases show several position states
- PASS edge cases: no page errors
- PASS 100 stations: one marker per station
- PASS 100 stations all loaded
- PASS 100 stations: no page errors
- PASS 500 stations: one marker per station
- PASS 500 stations all loaded
- PASS 500 stations: no page errors
- PASS 1000 stations: one marker per station
- PASS 1000 stations all loaded
- PASS 1000 stations: no page errors
