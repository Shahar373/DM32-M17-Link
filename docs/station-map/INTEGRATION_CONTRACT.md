# Integration contract `m17link.location.v1`

Phase 13A · Session 2 · for Session 1 (firmware, SDR decoder, Studio, Telegram) and Session 3 (Raspberry Pi
home station, deployment, dashboard). Nothing in this document changes their code: it says how they can connect
to the Station Map later, and what the map needs from them ([§8](#8-requests-to-other-sessions)).

## 1. The contract in one paragraph

A producer sends **reports** in the schema `m17link.location.v1` ([LOCATION_SCHEMA.md](LOCATION_SCHEMA.md),
JSON Schema at `station_map/m17link_station_map/schema/m17link.location.v1.schema.json`), one JSON object per
report, either as **JSON Lines** (a file or standard input) or to the **authenticated local API** of a running
map. The map validates, de-duplicates and stores them, and decides what to show. A producer never decides
status, identity merging or retention, and never fills in a value it does not have. The contract is independent
of the radio and of the transport: SDR, gateway, Studio, a file, or the simulator all look the same.

## 2. Transports

| Transport | Use | Authentication | Code |
|---|---|---|---|
| JSONL file or stdin | offline replay, tests, batch import, a producer that writes a log | file access | `python -m m17link_station_map replay FILE` (`-` for stdin; `--offline` writes into the database without a running map; `--realtime --speed N` keeps the original spacing) |
| `POST /api/v1/events` | a producer that sends occasionally | `Authorization: Bearer <ingest token>` | body: one object, a JSON array, or JSON Lines; ≤ 5 000 reports, ≤ 1 MiB. Response: one result per report |
| WebSocket `/api/v1/ingest` | a producer that streams | same header on the upgrade request | each message: one object, an array or JSON Lines; each reply: `{"accepted", "outcomes", "errors"}` |
| In-process | Studio embedding, tests | none (same process) | `Engine.ingest_many(events)` or `adapters.base.engine_sink(engine)` |
| Page import | an operator with a file | the page's own token | Settings → Data → *Import* (CSV, JSON, JSONL), relabelled `file-replay` |

The **ingest token** is created at the first start in `<data folder>/ingest_token`
(`python -m m17link_station_map token --show` prints it). The producer's `source` must be on `allowed_sources`
in `<data folder>/config.json`; the operator adds it. A rejected source is counted and visible in the status
bar's sources indicator.

Results per report: `position`, `late`, `no_fix`, `heard`, `withdrawn`, `duplicate`, `untrusted_source`,
`rejected` (with error codes), plus warnings. A producer should log rejections, not retry them.

## 3. Reading from the map

| Endpoint | Content |
|---|---|
| `GET /api/v1/health` | `{"ok", "version", "schema"}` (also for monitoring) |
| `GET /api/v1/stations` | all stations with their computed status, last position, times, receivers, channels |
| `GET /api/v1/stations/{id}` | one station |
| `GET /api/v1/history?station_id=…&start=…&end=…` | stored track points (history must be enabled) |
| `GET /api/v1/diagnostics` | redacted counters for monitoring (no coordinates, callsigns or tokens) |
| WebSocket `/api/v1/live` | a `snapshot`, then a `delta` every 0.25 s with the stations that changed; answers `{"type":"ping"}` |
| `GET /api/v1/schema` | the JSON Schema |

All of these are on 127.0.0.1 by default. With `--host` (another interface) every call needs the access token.

## 4. Code provided

| Piece | Path |
|---|---|
| JSON Schema | `station_map/m17link_station_map/schema/m17link.location.v1.schema.json` |
| Example events (synthetic) | `station_map/examples/events.jsonl` |
| Parser (size, depth, NaN limits) | `validation.parse_json_event` |
| Validator | `validation.validate_event` and `python -m m17link_station_map validate FILE` |
| Python client (standard library only) | `client.StationMapClient`, `client.make_event`; example `station_map/examples/client_example.py` |
| File / stdin replay adapter | `adapters/replay.py` (`ReplayAdapter`, `from_path`) |
| Simulated WebSocket producer | `tools/station_map/ws_producer.py` |
| M17 format converters | `adapters/m17.py`: `decode_vd_location`, `vd_location_event`, `meta_gnss_event` |
| Studio embedding interface | `adapters/studio.py`: `EmbeddedStationMap`, `contact_event` |
| Adapter protocol | `adapters/base.py`: `LocationAdapter` (`name`, `run(sink)`, `stop()`), `engine_sink`, `client_sink` |

A minimal producer in any language:

```text
POST http://127.0.0.1:8417/api/v1/events
Authorization: Bearer <token>
Content-Type: application/json

{"schema_version":"m17link.location.v1","source":"sdr-rsp1a","callsign":"SIM-A01","latitude":30.61,
 "longitude":34.80,"fix_valid":true,"received_time_utc":"2026-12-01T10:15:31Z","consent_state":"shared"}
```

## 5. How Session 1 can connect

### 5a. SDR decoder (`sdr/`)

Today the SDR pipeline drops VD location messages ([GPS_FIRMWARE_AUDIT.md](GPS_FIRMWARE_AUDIT.md) §4). When it
decodes one, it can:

1. call `adapters.m17.vd_location_event(body, callsign=…, source="sdr-rsp1a", received_time=…, receiver_id=…,
   channel=…, frequency_hz=…, rssi_dbm=…, snr_db=…, message_id=…)` (pure Python, no dependency on the map), and
2. send the dict with `StationMapClient.send([...])`, or write it as one line to a JSONL file that the map
   replays, or stream it over the WebSocket.

`message_id` becomes `event_id` (`vd:<CALLSIGN>:<id>:<30-s window of the receive time>`), so the same message
heard by two receivers is merged, while a reused message id minutes later is not. With META GNSS
in an LSF, use `meta_gnss_event` with the decoded `m17_gnss_t` fields. The operator adds `sdr-rsp1a` (or the
name used) to `allowed_sources`.

### 5b. Gateway / Telegram

The gateway already keeps lat/lon columns for contacts. It can forward the same reports with
`source: "gateway"`. It must forward only what it received, with `consent_state: "shared"` only for positions the
sender transmitted deliberately, and must not publish positions to Telegram on the map's behalf: the map has no
outgoing connection, and any publication is a separate decision of the gateway's owner.

### 5c. Native Windows Studio (PySide6)

`adapters/studio.py` is the interface; it has no Qt dependency:

```python
from m17link_station_map.adapters.studio import EmbeddedStationMap, contact_event

emb = EmbeddedStationMap(data_dir=studio_data_dir / "station_map", port=8418)
url = emb.start()          # background thread, 127.0.0.1 only; returns http://127.0.0.1:8418/?embed=1
web_view.setUrl(QUrl(url))  # QWebEngineView tab; embed=1 hides the application title
# in the messenger "station" signal handler:
emb.push([contact_event(contact.callsign, contact.lat, contact.lon)])
...
emb.stop()
```

`contact_event` sets `fix_time_utc: null` (Studio's contact has no fix time), so the map shows
"fix time unknown" and never "Current" for such positions. Studio would add `m17link-station-map`'s three
runtime packages (FastAPI, uvicorn, websockets) to its packaging, or run the map as a separate process with
`START_MAP.bat` and only open the URL.

### 5d. Firmware

No change is needed for the map to work with today's VD location (option A below). Better data needs one of
the options in §6, chosen by Session 1.

## 6. Adapters for the GPS report options of the audit

([GPS_FIRMWARE_AUDIT.md](GPS_FIRMWARE_AUDIT.md) §7)

| Option | Status in the map | What the map shows |
|---|---|---|
| **A. VD type 2 as it is** (11 bytes, no time) | implemented: `vd_location_event` with `decode_vd_location` (`version: 1`) | position with **fix time unknown**, at best "Recent" (never "Current"); a position sent twice by two receivers is merged only by the coordinates-within-10-s rule; a fixed (typed-in) position cannot be told from GPS |
| **B. VD type 2, v2 body** (16 bytes: v1 + `fix_time:u32` + `src_q:u8`) | implemented as a **proposal** (`version: 2` when `len == 16`), tested with locally built vectors; no firmware sends it | full status from the fix time; exact duplicate detection; a `fixed` (typed-in) source is **not** shown as a GPS fix: it is sent with `fix_valid: false`, so its coordinates are dropped and the station shows "No GPS fix"; `dmr`/`other` are kept |
| **C. M17 META GNSS** in the LSF | implemented: `meta_gnss_event` (validity bits 3 position, 2 altitude, 1 speed/bearing, 0 radius) | like A (no time field); `radius` is shown as reported accuracy |

Whatever is chosen, the map's side is one function; the schema does not change.

## 7. How Session 3 (Raspberry Pi home station) can connect

| Need | How |
|---|---|
| Run the map on the Pi | `./start_map.sh` (venv + three wheels, all available for aarch64), or a systemd unit running `python -m m17link_station_map serve --data-dir /var/lib/m17link-station-map`. **Performance on a Pi 5 has not been measured** (see [PERFORMANCE.md](PERFORMANCE.md)) |
| Feed it | the home station's SDR or gateway process posts reports as in §5a/§5b, on the Pi's loopback |
| Show it in the dashboard | **link** to the map's URL, or put it in an `<iframe>`: add the dashboard's origin to `frame_ancestors` in `config.json` (e.g. `["http://homestation.local:8080"]`), otherwise the page's CSP refuses to be framed |
| Behind a reverse proxy on the same Pi | forward a whole host or port (not a sub-path: the page uses absolute `/api/…` paths) to `127.0.0.1:8417` and list the public host name in `extra_hosts`, otherwise the DNS-rebinding guard answers 421 |
| Directly on the LAN | `--host 0.0.0.0` (or the Pi's address): every page and API call then needs the access token (`/login?key=<token>` once per browser) |
| Monitoring | `GET /api/v1/health` (liveness), `GET /api/v1/diagnostics` (counters, DB size, recovery flag, live clients, slowest broadcast), the `check` command for a self-test |
| Backups | the SQLite file in the data folder (WAL mode: copy while stopped, or use SQLite's online backup) |

## 8. Requests to other sessions

These are requests, not changes made here.

**Session 1**

1. *Masking `share_location` on load* — `m17l_msgr_save` would persist the radio's sharing setting if
   persistence is enabled; it should be masked to OFF on load so that sharing is off after every restart, as in
   the map ([GPS_FIRMWARE_AUDIT.md](GPS_FIRMWARE_AUDIT.md) §3).
2. *Sign bug* in the Stations toast for −1 < x < 0 (the minus sign is lost): see the audit for file and line.
3. *SDR*: decode VD location (and META GNSS) instead of dropping it, and send it to the map (§5a).
4. *Fix time*: choose option A, B or C (§6); for B, extend the VD vectors and the Python SDK together.
5. *Read `core/position/position.h` upstream* to learn whether fix time, speed, heading and the fixed/live
   source are available at all on the radio.
6. *Studio*: if a map tab is wanted, adopt `adapters/studio.py` (§5c).
7. *CI* (proposal, not added: CI workflows are not Session 2's): a job running
   `python -m pytest tests/station_map -q` on Python 3.12 (Linux and Windows), with Node.js present for the JS
   parity test.

**Session 3**

1. Decide link vs iframe for the dashboard and send the dashboard origin for `frame_ancestors`.
2. Measure the map on a Raspberry Pi 5 with `tools/station_map/perf_run.py` (same commands as in
   PERFORMANCE.md) before any claim about Pi performance.
3. Decide the data-folder location and backup policy on the Pi.
