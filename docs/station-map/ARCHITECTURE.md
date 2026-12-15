# Station Map architecture

Phase 13A · Session 2 · package `station_map/m17link_station_map` (≈ 4 000 lines of Python, ≈ 1 900 lines of
HTML/CSS/JS, three runtime dependencies)

## 1. Goals that shaped the design

1. Works **offline** and **locally**: no cloud, no internet, all assets bundled, loopback by default.
2. **Honest about data**: never invents a position, a time or an accuracy; stale data never looks current.
3. **Small**: runs from a plain Python 3.12 venv on Windows 11 x64, and is meant to run on a Raspberry Pi 5
   (not yet measured there) and inside Studio.
4. **Transport-independent**: every input becomes `m17link.location.v1` before the core sees it.
5. Testable without hardware: deterministic simulator, fixed clocks, in-process server tests.

## 2. Components

```text
 producers                      Station Map process (Python, one asyncio loop + worker threads)              browser
 ─────────                      ─────────────────────────────────────────────────────────────                ───────
 SDR / gateway / Studio ─┐
 (future, Session 1)     │ HTTP POST /api/v1/events ┐
 ws_producer.py ─────────┼ WS /api/v1/ingest ───────┤   ┌────────────┐   ┌────────┐   ┌───────┐
 replay FILE|- ──────────┘                          ├──▶│ validation │──▶│ engine │──▶│ store │ SQLite WAL
 page import (CSV/JSON) ────────────────────────────┤   └────────────┘   │ identity│   └───────┘
 built-in simulator (runner, 0.25 s tick) ──────────┘                    │ dedupe  │
                                                                         │ status  │── changes ──┐
                                                                         └────────┘              │
 MBTiles files ──▶ mbtiles.MapRegistry (LRU cache) ──▶ GET /tiles/{id}/{z}/{x}/{y} ─────────────────┼──▶ Leaflet
                                                                                                  │    map
                                                              broadcaster (every 0.25 s) ◀────────┘
                                                              WS /api/v1/live: snapshot + deltas ─────▶ app.js
```

| Module | Responsibility |
|---|---|
| `model.py` | dataclasses: `LocationEvent`, `Station`, `Position`, `LinkQuality`; status constants |
| `timeutil.py` | strict UTC parsing (offset required, 2015–2100), ISO formatting |
| `identity.py` | callsign / station-id normalisation, alias table (cycle-safe) |
| `validation.py` | JSON parsing with limits; `validate_event` → event + warnings, or errors |
| `engine.py` | the core: source allow-list, aliasing, de-duplication, consent, position update (late reports), status classification, history rows, change tracking, operator actions |
| `store.py` | SQLite (WAL, `synchronous=NORMAL`): stations (JSON), positions, seen keys, aliases, bookmarks, settings; integrity check and recovery on open |
| `geo.py` | WGS-84 Vincenty distance (haversine fallback), bearing, DMS, Maidenhead, simplification with antimeridian unwrap |
| `mbtiles.py` | MBTiles reading (TMS/XYZ), validation, import, tile-folder packing, byte-bounded LRU cache, registry of map folders |
| `export.py` | CSV / JSON / GeoJSON (antimeridian split) / GPX / KML export; safe import |
| `privacy.py` | own-station sharing state (memory only), pseudonymised diagnostics |
| `config.py` | `config.json` with defaults; data folder per OS |
| `server.py` | FastAPI app: page, static files, REST, two WebSockets, tiles, guards (Host, Origin, tokens, CSP, size limits), background broadcaster and maintenance |
| `simulation/` | deterministic seeded simulator and its asyncio runner |
| `adapters/` | `base` (protocol, sinks), `replay`, `m17` (VD location, META GNSS), `studio` (embedding) |
| `cli.py` | `serve`, `demo`, `replay`, `validate`, `maps`, `export`, `delete-history`, `token`, `check`, `paths` |
| `web/` | `index.html` (layout, SVG icons), `styles.css` (themes, RTL via logical properties, responsive), `i18n.js` (English, Hebrew), `geo.js` + `status.js` (same rules as Python, checked by a test), `app.js` (the application), `vendor/` (Leaflet 1.9.4, Leaflet.markercluster 1.5.3) |

## 3. Data flow of one report

1. **Transport** receives bytes; size limits apply (8 KiB per report, 1 MiB per request).
2. **Parse** (`parse_json_event`): JSON object, depth ≤ 4, no `NaN`/`Infinity`.
3. **Validate** (`validate_event`): required fields, types, ranges; unusable secondary values dropped with a
   warning; coordinates kept only with `fix_valid: true`; null island refused; times checked.
4. **Engine** (one lock, one SQLite transaction per batch):
   source allow-list → alias resolution → station lookup (real/simulated must match) → dedupe keys →
   "heard" update (receivers, channels, callsign, battery, link) → consent → position update or *late* →
   history row (if enabled for real/simulated) → mark changed.
5. **Broadcaster** (every 0.25 s): `take_changes()` → one `delta` message with the changed stations' views and
   the summary, to every live client. Slow clients are dropped rather than blocking the loop.
6. **Page**: `onDelta` updates its view map, its marker for each changed station (one marker per station id),
   the trail, the list and the details panel. Status is recomputed in the page every second from the same
   rules, so ages advance without server traffic.

The engine runs in a worker thread (`asyncio.to_thread`) so that ingest never blocks the event loop.

## 4. Why these choices

| Decision | Alternatives considered | Reason |
|---|---|---|
| **FastAPI + uvicorn** | standard-library `http.server`; Flask; aiohttp | WebSocket and typed routes in one small stack with wheels for Windows x64 and aarch64; the standard library has no WebSocket server; Flask needs extra packages for WebSocket |
| **WebSocket** for live updates | Server-Sent Events | one connection carries the snapshot, deltas and ping/pong for latency measurement; the same mechanism serves ingest. SSE would need a second channel for the page's pings |
| **Leaflet** (raster) | MapLibre GL (vector) | 148 kB minified (+34 kB clustering) against ≈ 800 kB for MapLibre GL, no WebGL requirement (works in any browser, remote desktop and low-end machines), raster MBTiles are the most common offline format, BSD-2 licence. Vector tiles are a later option (KNOWN_ISSUES) |
| **SQLite WAL** | JSON files; PostgreSQL | single file, transactional, concurrent readers, in the standard library; WAL keeps reads (history, export) from blocking ingest |
| Stations as JSON rows, positions as columns | full normalisation | the station record changes shape often (receivers, channels, counters); the history needs range queries by time and station |
| **Batch broadcast every 0.25 s** | push per event | bounds browser work at 4 updates/s whatever the event rate; 500 stations stay smooth |
| **Status computed on both sides** from the same rules | server only | ages change every second without events; a test runs the JS rules under Node.js against the Python ones |
| **Marker clustering** (optional, on by default) | none | 500–1000 stations stay readable; clustering stops at zoom 12 |
| Vanilla JS modules, no build step | React/Vue + bundler | nothing to install for the UI, nothing to download at run time, easy to audit |

## 5. Threads and concurrency

* One asyncio event loop (uvicorn) handles HTTP, WebSockets, the broadcaster, maintenance (every 60 s:
  retention, dedupe-key pruning) and the simulator runner.
* Engine work runs in the default thread pool; the engine has one re-entrant lock; the store has its own lock
  and one connection (`check_same_thread=False`).
* Each MBTiles file has its own read-only connection and lock; the tile cache has a lock.

## 6. Storage schema (SQLite, `station_map.sqlite`)

| Table | Content |
|---|---|
| `meta` | `schema_version` of the database (now 2; a version-1 database is upgraded on open by rebuilding `seen`; a newer one is refused) |
| `stations` | `station_id`, `data` (JSON of the `Station`), `updated` |
| `positions` | history: station, time, fix time, received time, lat, lon, alt, speed, heading, accuracy, receiver, channel, source, `simulation`, `late`; indexed by (station, time) and time |
| `seen` | dedupe keys (16-byte BLAKE2b hash, `WITHOUT ROWID`) with the station and receivers, 1 hour; the last 2 minutes are also cached in memory |
| `aliases` | old id → new id |
| `bookmarks`, `settings` | user data |

## 7. Front end

Single page, no framework: top bar (search, map source, status filters, language, theme, sharing indicator,
connection), left panel (station list, sort and filter, keyboard navigation), map (markers, labels, trails,
reference point, measurement, grid, bookmarks, context menu), right details panel, bottom bar (counters,
latency, database, simulation). Hebrew uses `dir="rtl"` and CSS logical properties; coordinates, callsigns
and numbers are isolated with `dir="ltr"` spans so they do not reorder. Dark and light themes have separate
palettes; `tests/station_map/test_contrast.py` checks WCAG 2.1 AA (4.5:1 for text and for the status colours,
which also appear as text; 3:1 for icon-only colours) on every panel background of both themes; the dark map is a CSS filter over the raster tiles.

## 8. Extending

* **New transport**: write an adapter that produces `m17link.location.v1` dicts and hands them to a sink
  (`adapters/base.py`). No change to the core.
* **New field**: add it to the schema (optional), `KNOWN_FIELDS`, `LocationEvent`; a test checks that the JSON
  Schema and the validator list the same fields.
* **New map format**: implement a source with `tile(z, x, y)` and `info()` and register it in `MapRegistry`.
