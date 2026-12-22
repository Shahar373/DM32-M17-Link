# Third-party components of the M17Link Station Map

## Bundled in this folder

| Component | Version | Licence | Where | Use |
|---|---|---|---|---|
| Leaflet | 1.9.4 | BSD 2-Clause, © 2010-2023 Volodymyr Agafonkin, © 2010-2011 CloudMade | `m17link_station_map/web/vendor/leaflet/` (licence text in `LICENSE`) | map engine |
| Leaflet.markercluster | 1.5.3 | MIT, © 2012 David Leaver | `m17link_station_map/web/vendor/markercluster/` (licence text in `LICENSE`) | marker clustering |
| Natural Earth | 1:10m physical and cultural vectors (5.x) | **public domain** (<https://www.naturalearthdata.com/about/terms-of-use/>) | rendered into `m17link_station_map/data/demo-natural-earth.mbtiles` by `tools/station_map/make_demo_map.py`; no Natural Earth file is redistributed in its original form | demonstration base map, credited "Made with Natural Earth" |

The vendored JavaScript files are the unmodified release files (SHA-256 of `leaflet.js` starts `db49d009`,
of `leaflet.markercluster.js` `1e4e1d22`).

## Online map tiles (opt-in, not bundled)

OpenStreetMap standard tiles, loaded by the browser only after the operator enables them: data
(c) OpenStreetMap contributors (ODbL), use under <https://operations.osmfoundation.org/policies/tiles/>.
Other providers configured in `online_tile_sources` are under their own terms.

## Installed by INSTALL_MAP.bat / start_map.sh (not bundled)

Direct: FastAPI (MIT), uvicorn (BSD 3-Clause), websockets (BSD 3-Clause). Pulled in by them (versions as
installed during Phase 13A testing): Starlette (BSD 3-Clause), Pydantic and pydantic-core (MIT), AnyIO (MIT),
h11 (MIT), click (BSD 3-Clause), idna (BSD 3-Clause), typing-extensions (PSF), typing-inspection (MIT),
annotated-types (MIT), annotated-doc (MIT).

Tests and tools only: pytest (MIT), httpx (BSD 3-Clause), Pillow (MIT-CMU), NumPy (BSD 3-Clause), reportlab
(BSD), Playwright (Apache 2.0) with Chromium (BSD 3-Clause and others).
