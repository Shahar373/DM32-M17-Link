# Privacy and security of the Station Map

Phase 13A · Session 2 · code: `privacy.py`, `server.py`, `engine.py`, `config.py`, `export.py`

A station map shows where people are. The design starts from that: **nothing about a real person's position is
shown, stored, sent or exported unless it has to be, and the defaults are the safe ones.**

## 1. Own-station location sharing

| Property | Value |
|---|---|
| Default | **OFF** |
| After a restart | **OFF**, always (the state is kept in memory only, never in `config.json` or the database) |
| Turning it on | Settings → Privacy, then typing the phrase `share my location` (or `POST /api/v1/sharing` with `{"enabled": true, "confirm": "share my location"}` from the page) |
| What it does in Phase 13A | **Nothing is transmitted.** The state is only exposed (`GET /api/v1/sharing` → `"transmit_implemented": false`) for a future transport that is separately designed and approved, and which must check it before *every* transmission |
| Automatic location transmission | **Not implemented anywhere in this application.** There is no code path that sends a position to a radio, a network or any service |

The radio's own `share_location` setting (see [GPS_FIRMWARE_AUDIT.md](GPS_FIRMWARE_AUDIT.md) §3) is independent
of this switch and is not touched by the map.

## 2. Consent of the stations shown

* Coordinates are used only from reports with `consent_state: "shared"`. Reports with `unknown` keep the station
  as "heard" and drop the coordinates (warning `position_without_consent_discarded`). Adapters set `shared` only
  where the radio protocol itself is an explicit opt-in (M17Link VD location is sent only when the operator
  enabled sharing on their own radio).
* `consent_state: "withdrawn"` immediately removes the station's position from the map and, with the default
  `delete_history_on_withdraw: true`, deletes its stored history. The station remains in the list as
  **Sharing disabled**, with no position.
* The map never estimates a position from RSSI, receiver location or anything else. A station that does not
  share its position has no position.

## 3. What is stored, and for how long

| Data | Stored | Retention |
|---|---|---|
| Latest state per station (times, receivers, counters) | SQLite `stations` | until the station is deleted |
| Last position of a **real** station | only while `history.real_enabled` is on; else in memory, gone after a restart. One that was stored before stays in the file and is shown again, with its age, after a restart | until the station is deleted |
| Position history of **real** stations | **off by default** (`history.real_enabled: false`) | when enabled: `retention_hours` (default 24 h), at most `max_points_per_station` (default 20 000) |
| Position history of simulated stations | on (`history.simulation_enabled: true`) | same limits |
| Dedupe keys | `seen` | 1 hour |
| Bookmarks, UI settings | `bookmarks`, `settings` | until deleted |
| Ingest token | `<data>/ingest_token` | until deleted (a new one is created at the next start) |

Old history is pruned every minute. Deleting is always possible from the UI (details panel → *Delete history*;
Settings → *Delete all history*) and from the command line (`delete-history --station …` or for all, both with
`--yes`). Deleting a station removes its record and history. The database is a single file in the data folder
(`%LOCALAPPDATA%\M17Link\StationMap` on Windows, `~/.local/share/m17link-station-map` on Linux); a damaged file
is moved aside (`*.corrupt-<time>`), not deleted, so that the operator decides about it.

## 4. Export, import, diagnostics

* **Export** (CSV, JSON, GeoJSON, GPX, KML) contains coordinates. The page asks for confirmation before every
  export; the API refuses an export without `confirm=true` plus the page's anti-CSRF token; the CLI refuses
  without `--yes`. CSV text cells that start with `= + - @` are prefixed with `'` so that a spreadsheet does not
  run them as formulas.
* **Import** accepts CSV, JSON and JSON Lines up to 50 MB, validates every row with the same rules as live
  reports and relabels the rows `source: "file-replay"` (the original source is kept as
  `x-original-source`). An import cannot add a trusted source or bypass consent.
* **Diagnostics** (Settings → Diagnostics, `GET /api/v1/diagnostics`) are **redacted**: no coordinates, no
  callsigns, no display names, no messages, no tokens, no file paths. Stations and sources appear as salted
  pseudonyms (`station-1a2b3c4d`), with a salt that changes at every start, so two bundles cannot be linked.

## 5. Network exposure

| Measure | Detail |
|---|---|
| Loopback only by default | the server binds `127.0.0.1:8417`. Other hosts need `--host` (with a warning) |
| Access token when not on loopback | then every page and API call needs the token (cookie set via `/login?key=…`, or `Authorization: Bearer`) |
| Host-header check | on loopback, requests whose `Host` is not `127.0.0.1`/`localhost`/`[::1]` are refused (421): a hostile web page cannot reach the map through DNS rebinding |
| Origin check on the live WebSocket | a page from another origin cannot open the live feed |
| No CORS headers | other web pages in the browser cannot read the API |
| Anti-CSRF token for changes | every changing action (favourite, delete, merge, export, import, sharing, simulation, settings, bookmarks) needs the `X-M17Map-UI` token that is embedded in the page and changes at every start |
| Ingest token | `POST /api/v1/events` and the `/api/v1/ingest` WebSocket need `Authorization: Bearer <token>` from `<data>/ingest_token`, created with mode 0600 on Linux; on Windows the file is inside the user's own `%LOCALAPPDATA%` |
| Source allow-list | even with the token, only sources in `allowed_sources` reach the map; others are counted and listed (with counts) in the sources indicator of the status bar and in `GET /api/v1/sources`, so the operator can decide |
| Content-Security-Policy | the page loads scripts, styles and tiles only from itself (plus configured online tile hosts, none by default); `frame-ancestors 'self'` |
| Body limits | 8 KiB per report, 5 000 reports or 1 MiB per HTTP request or WebSocket message, 50 MB per import, 4 KiB per live-feed message |
| No cloud, no telemetry | the application makes **no** outgoing connection. Online tiles are off by default: the operator enables OpenStreetMap on the page or adds a source in `config.json`; the browser then sends tile numbers of the area in view to that provider ([details](../development/STATION_MAP_FP2.md#privacy-of-online-tiles)) |

**Read access on loopback.** Any program running on the same computer under any account can read
`GET /api/v1/stations` (it cannot change anything without the page token or the ingest token). That is the
usual trust model of a local desktop tool; on a shared multi-user computer, run the map under `--host` with the
access token instead.

## 6. Committed data and screenshots

Every fixture, example, test and screenshot in this repository uses synthetic stations (`SIM-…`) around a
synthetic point in an empty desert area, or generated test patterns. No real callsign, operator position or
personal information is committed. The demo map is generated from public-domain Natural Earth data.

## 7. Open items for review

* Should the history of real stations be allowed at all without a per-station opt-in? Phase 13A keeps it off
  by default and global.
* Encryption at rest of the database: not implemented (the data folder is protected by the operating system
  account only).
* A future own-position transport (Session 1 / gateway) must: re-check `GET /api/v1/sharing` before every
  transmission, never cache the enabled state, and default to off after every restart of either side.
