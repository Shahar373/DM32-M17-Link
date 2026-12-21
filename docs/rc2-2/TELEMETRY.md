# RC2.2: location and telemetry (EXPERIMENTAL, host only)

Status: **HOST_VERIFIED, SIMULATION_VERIFIED, SYNTHETIC data only. Hardware NOT_VERIFIED.** No firmware, radio UI,
on-air protocol, persistent storage, Telegram or production default is changed. Nothing in this work transmits.

Code: `host/sdk/python/m17link/telemetry/`. Tests: `tests/sdk/test_telemetry.py` (32). Demo:
`cd host/sdk/python && python -m m17link.telemetry.demo --out /tmp/telemetry_demo` (deterministic, seed 7).

## 1. Audit: what is reused

| Existing | Reused as | Not duplicated |
|---|---|---|
| `m17link.position_rx` (`PositionReceiver`, `InboundPosition`, RX_META pairing, provenance) | `model.from_inbound_position` | Packet decoding and RX_META pairing stay there |
| `m17link.location` (v1, format B, META GNSS decode/encode, `location.v1` events) | `locv2` calls it for v1 and B; `to_location_event` / `from_location_event` | No second v1/B codec |
| Station Map `geo.haversine_m`, `bearing_deg` | Same formulas, parity test | The SDK installs without the map, as `location.py` already does (parity test pattern of Phase 16) |
| Station Map export/import (CSV, JSON, GeoJSON, GPX, KML; JSONL import) | `export.to_location_jsonl` writes events its `parse_import` accepts (tested) | Map-point exports stay in the map |
| Gateway `linkq.py` (radio debug view lq.*, per-transmission counts) | Not touched: it has no message identity, so it is **not** joined to positions | – |
| `LOCATION_V2_PROPOSAL.md` layouts | `locv2` offline reference | Live protocol stays v1 |

## 2. Feature matrix

| Feature | Module | Status |
|---|---|---|
| Normalized record: station, lat/lon, altitude, speed, course, fix time, receive time, accuracy, satellites, fix validity, battery, RSSI/SNR/quality, message id | `model.TelemetryRecord` | HOST_VERIFIED |
| Per-field provenance DECLARED / MEASURED / REMOTE / DERIVED; missing = `None`; fix time never taken from receive time | `model` | HOST_VERIFIED |
| Bounded store (stations LRU, records per station), duplicate drop | `model.TelemetryStore` | HOST_VERIFIED |
| Distance, bearing, 16-point cardinal, altitude difference (only if both known) | `geo.relative` | HOST_VERIFIED |
| Position age from fix time; "unknown" without one (report age given apart) | `geo.position_age` | HOST_VERIFIED |
| Cumulative distance; invalid, duplicate, out-of-order, jitter, outlier handling; stationary/walking/vehicle | `geo.track_summary` | HOST_VERIFIED, SYNTHETIC |
| Link quality history: local (RX_META of that packet) and remote kept apart; identity required; map points only where measured (`coverage_inferred: false`) | `linkq` | HOST_VERIFIED |
| CSV / GeoJSON / GPX with schema `m17link.telemetry.v1`, units, RFC 3339 UTC times; Station Map JSONL | `export` | HOST_VERIFIED |
| Alerts: stale position, lost fix, low battery, link restored, distance threshold; edge triggered, cooldown, rate limit; mock sink only | `alerts` | HOST_VERIFIED |
| Location v2 offline encoder/decoder and cost comparison | `locv2` | HOST_VERIFIED (offline) |
| Fixed vs smart reporting study under a reports-per-hour budget | `sim` | SIMULATION, SYNTHETIC |

## 3. Location v1 vs v2 candidates (offline)

Sizes as in the proposal: VD overhead 8 B, packet overhead 3 B, 25 B per frame. Air time is an estimate (data frames +
preamble, LSF, EOT at 40 ms each), not measured.

| Layout | Body | Packet payload | Frames (broadcast / addressed) | Fix time | Source, 2D/3D | v1 receiver | Status |
|---|---:|---:|---|---|---|---|---|
| v1 | 11 B | 22 B | 1 / 2 | – | – | accepts | **live** |
| B (proposal, SDK) | 16 B | 27 B | 2 / 2 | 1 s, absolute | yes | drops by length, never misreads | offline |
| C1 (proposal §2 example) | 14 B | 25 B | 1 / 2 | 2 s, mod ~388 d, needs receive time | – | drops | offline |
| C2 (proposal §2 example) | 14 B | 25 B | 1 / 2 | 2 s, time of day, ±12 h of receive time | yes | drops | offline |
| META GNSS (LSF) | 0 B extra | – | no extra frame | – | validity bits, radius | n/a | existing |

Precision: VD positions 1e-7° (~1.1 cm), altitude 1 m; META GNSS ~1.2 m latitude, 0.5 m altitude. C1 and C2 have the
same length and cannot be told apart on air: only a capability bit could choose (proposal §4.3). A truncated time is
resolved only with a reference (host receive time) and is otherwise unknown. Finding: an **addressed** v1 report
already takes 2 frames (28 B payload).

Proposal vs future: fix time, source and 2D/3D are in the proposal. Speed, course, satellites, HDOP and battery are
**future extensions** (`locv2.FUTURE_FIELDS`); no layout here carries them, and the telemetry record accepts them only
when a source declares them.

## 4. Smart reporting study (SYNTHETIC, seed 7, budget 60 reports/h)

Route: 10 min stationary, 15 min walking, 20 min vehicle, 2 min GPS loss, 5 min vehicle, 10 min stationary.

| Policy | Reports | Air time (est.) | Battery proxy* | Mean / p95 error | Mean age |
|---|---:|---:|---:|---|---:|
| fixed 60 s | 60 | 9.6 s | 48 | 226 / 783 m | 32 s |
| fixed 300 s | 12 | 1.9 s | 10 | 946 / 3615 m | 156 s |
| smart (30–600 s, 150 m, 30°) | 61 | 9.8 s | 49 | 218 / 708 m | 110 s |
| smart sparse (60–600 s, 400 m, 45°) | 31 | 5.0 s | 25 | 249 / 769 m | 142 s |

\* transmit seconds × an assumed relative power; not a battery measurement. Smart sparse halves the reports of
fixed 60 s for ~10 % more mean error; the budget caps every policy. No radio setting is involved.

## 5. Compatibility

- `m17link.location.v1` events and `InboundPosition` are unchanged; the new record reads and writes them.
- A legacy VD v1 event says `fix_valid: true` (map contract); read from `InboundPosition` the record keeps `None`.
- Station Map import accepts the JSONL export (test). SDK packaging adds `m17link.telemetry`.

## 6. Not verified

Any HARDWARE reception; real battery, satellite or SNR values (no live protocol carries them); on-air Location v2
(owner decision, not made here); Vincenty vs haversine (<0.5 % at these distances).
