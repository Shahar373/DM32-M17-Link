# Location schema `m17link.location.v1`

Phase 13A · Session 2 · machine-readable form:
[`station_map/m17link_station_map/schema/m17link.location.v1.schema.json`](../../station_map/m17link_station_map/schema/m17link.location.v1.schema.json)
(JSON Schema 2020-12; also served by a running map at `GET /api/v1/schema`).

One JSON object is one **report**: one radio heard one station once. A file or stream of reports is JSON Lines
(one object per line). The schema is the input to the Station Map. It is **not** a wire format: radios keep
sending M17 VD type 2 or META GNSS, and an adapter turns those into this schema
(see [INTEGRATION_CONTRACT.md](INTEGRATION_CONTRACT.md)).

## 1. Rules that hold for every field

1. **Unavailable means absent or `null`.** No field is ever filled with a placeholder. There is no `0, 0`
   sentinel. A report with no position is still a valid report: it updates "last heard".
2. **Coordinates are used only when `fix_valid` is `true` and both latitude and longitude are present.**
   Coordinates sent with `fix_valid` `false` or `null` are discarded (warning `coordinates_without_valid_fix`).
3. **Coordinates are used only from `consent_state: "shared"`.** `unknown` keeps the station as "heard" and drops
   the coordinates (warning `position_without_consent_discarded`). `withdrawn` removes the station's
   position and, by default, its stored history.
4. **Nothing is estimated.** The map never derives a position from RSSI, SNR, receiver location, channel or
   anything else. `link_quality` is shown as measured and is never used for position.
5. **All times are UTC** and must carry an offset (`Z` or `+hh:mm`). A timestamp without an offset is rejected
   (`no_timezone`), because the map cannot know which local time it meant. A change of the PC's time zone or
   daylight-saving time has no effect: storage and computation use UTC seconds; only the display is local.
6. **Accuracy is what the producer reported.** `accuracy_m` is shown as received, never computed.
7. **Unknown fields** are ignored with a warning, except `x-…` fields, which are kept for extensions.
8. **Size limits:** one report ≤ 8 KiB, nesting depth ≤ 4, `NaN` and `Infinity` refused.

## 2. Fields

| Field | Type | Required | Meaning and checks |
|---|---|---|---|
| `schema_version` | `"m17link.location.v1"` | **yes** | Exactly this string. |
| `source` | string ≤ 64 | **yes** | Producer identity (e.g. `sdr-rsp1a`, `gateway`, `studio`, `file-replay`, `simulator`). Must be on the allow-list (§5). |
| `event_id` | string ≤ 128 | no | Producer id of this report. The same transmission heard by two receivers should carry the same id where the producer can know it. |
| `station_id` | string `^[A-Za-z0-9][A-Za-z0-9:/.\-_]{0,63}$` | no | Stable identity. Default `M17:<CALLSIGN>`. Upper-cased. See [STATION_IDENTITY.md](STATION_IDENTITY.md). |
| `callsign` | string `^[A-Z0-9][A-Z0-9/.\-]{0,15}$` (after trim + upper-case) | one of `station_id` / `callsign` | |
| `display_name` | string ≤ 64 | no | Shown next to the callsign. Strings with control characters are rejected. |
| `latitude` | number −90…90 | no | WGS-84 degrees. |
| `longitude` | number −180…180 | no | WGS-84 degrees; 180 is stored as −180. |
| `altitude_m` | number | no | Metres above mean sea level. Outside −500…20000 → dropped with a warning. |
| `speed_kmh` | number | no | Ground speed. Outside 0…2000 → dropped. |
| `heading_deg` | number | no | Course over ground, degrees true. Outside 0…360 → dropped. |
| `accuracy_m` | number | no | Horizontal accuracy **as reported**. Outside 0…100000 → dropped. |
| `fix_time_utc` | RFC 3339 with offset | no | Time of the GPS fix. More than 120 s after the receive time → dropped (`fix_time_untrusted`); an unparsable fix time is dropped with `fix_time_<code>`. Either way the position is kept with **fix time unknown**. |
| `position_age_s` | number ≥ 0 | no | Age of the fix when received; if `fix_time_utc` is missing, `fix_time = received − age` (warning `fix_time_from_position_age`). |
| `received_time_utc` | RFC 3339 with offset | no | When the receiver got the report. Defaults to the map's ingest time. More than 120 s ahead of this computer's clock → rejected (`received_in_future`). |
| `fix_valid` | boolean | no | `true` = the coordinates are a valid fix; `false` = the radio reports no fix (the station shows **No GPS fix**); absent = unknown. |
| `receiver_id` | string ≤ 64 | no | Which receiver heard it. |
| `channel` | string ≤ 32 | no | Channel or talkgroup label. |
| `frequency_hz` | integer | no | 1 kHz…300 GHz or dropped. |
| `protocol` | string ≤ 32 | no | e.g. `m17-vd-location-v1`, `m17-meta-gnss`, `simulation`. |
| `battery_percent` | number 0…100 | no | |
| `link_quality` | object | no | `rssi_dbm`, `snr_db`, `ber`, `quality_percent`. Measurements only. |
| `simulation` | boolean | no | `true` for synthetic data. Accepted only from the source `simulator`; the UI marks such stations SIMULATION. |
| `consent_state` | `shared` / `withdrawn` / `unknown` | no (default `unknown`) | See §1 rule 3. |
| `boot_id` | string ≤ 64 | no | Changes when the radio restarts; scopes `sequence`. |
| `sequence` | integer 0…2³²−1 | no | Per-boot report counter. |
| `message` | object | no | `{ "text": ≤ 256 chars }`, shown in the details panel (last 5). |
| `x-…` | any | no | Extension fields, kept but not interpreted. |

### Errors (report rejected) and warnings (report kept)

The response of `POST /api/v1/events` and the `validate` command give one result per report:
`outcome` ∈ `position`, `late`, `no_fix`, `heard`, `withdrawn`, `duplicate`, `untrusted_source`, `rejected`.

* **Errors** (codes as returned): parsing — `event_too_large`, `event_too_deep`, `event_not_object`, invalid
  JSON or `NaN`/`Infinity`; structure — `not_object`, `schema_version`, `source_missing`, `identity_missing`
  (neither `station_id` nor `callsign`), `consent_state`, `coordinate_incomplete` (only one of latitude/longitude),
  `latitude_out_of_range`, `longitude_out_of_range`, `received_<timestamp code>` (`no_timezone`, `timestamp_format`,
  `timestamp_out_of_range` for years outside 2015–2100), `received_in_future`, and `<field>_type`,
  `<field>_length`, `<field>_control`, `<field>_not_finite` for a wrongly typed field.
* **Warnings** (report kept): `unknown_fields`; `<field>_out_of_range` (that value dropped);
  `coordinates_without_valid_fix`; `valid_fix_without_coordinates`; `null_island` (exactly 0, 0 with a valid fix:
  almost always an uninitialised receiver, so by default the coordinates are dropped and the report counts as
  "no fix"; `reject_null_island: false` keeps them); `fix_time_untrusted`; `fix_time_from_position_age`;
  `position_without_consent_discarded`; `late` (an older fix than the one shown: stored in history, marker not
  moved).

## 3. Times kept separately

The map never folds these into one "last seen":

| Shown as | Comes from | Changes when |
|---|---|---|
| **Last heard** | `received_time_utc` of any accepted report | any report, with or without position |
| **Position received** | `received_time_utc` of the last report with a usable position | a newer usable position |
| **Fix time** | `fix_time_utc` (or derived from `position_age_s`) | — ; if missing the UI says **fix time unknown** |
| **GPS state** | `fix_valid` of the latest report | a report with `fix_valid: false` turns the station to **No GPS fix** while its last position stays visible in grey with its age |
| **Connection** | the page's WebSocket | the top bar shows Live / Reconnecting / Offline |

The **position age** that drives the colour is `now − fix time` (or `now − received time` if the fix time is
unknown). A position with an unknown fix time is **never shown as Current**: at best Recent, with
"fix time unknown" in the details, because the radio may have re-sent an old fix.

## 4. Position states (configurable thresholds)

| State | Default rule | Marker |
|---|---|---|
| Current | age < 30 s | solid, full colour |
| Recent | 30 s ≤ age < 2 min | solid, lighter |
| Stale | 2 min ≤ age < 10 min | hollow ring, dashed outline, age label |
| Old | age ≥ 10 min | grey, small, faded |
| No GPS fix | latest report says `fix_valid: false` | crossed marker at the last position, or list only |
| Never | heard but no usable position yet | list only |
| Sharing disabled | `consent_state: "withdrawn"` | list only, no position kept |

Thresholds are in `config.json` → `thresholds` (`current_s`, `recent_s`, `stale_s`) and checked at start
(they must increase). The legend in the UI always shows the configured values.

## 5. Sources and trust

`source` is checked against `allowed_sources` in `config.json` (default: `["file-replay"]`, plus `simulator`
when simulation is allowed). Reports from any other source are counted (`untrusted_source`) and shown in the
sources indicator of the status bar and in `GET /api/v1/sources`, so the operator can add it, but they never reach the map. Ingest over HTTP or WebSocket
also needs the local ingest token (see [PRIVACY.md](PRIVACY.md)).

## 6. Examples

Full position from an SDR receiver:

```json
{"schema_version":"m17link.location.v1","source":"sdr-rsp1a","event_id":"rx1-000172","callsign":"SIM-A01",
 "latitude":30.6123,"longitude":34.8012,"altitude_m":512,"speed_kmh":42.5,"heading_deg":118,
 "fix_time_utc":"2026-12-01T10:15:30Z","received_time_utc":"2026-12-01T10:15:31.240Z","fix_valid":true,
 "receiver_id":"rx-sim-north","channel":"SIM-CH1","protocol":"m17-vd-location-v1",
 "link_quality":{"rssi_dbm":-97.5,"snr_db":11.2},"consent_state":"shared","boot_id":"b7","sequence":172}
```

Heard, no GPS fix (keeps the last position, marks the station No GPS fix):

```json
{"schema_version":"m17link.location.v1","source":"sdr-rsp1a","callsign":"SIM-A01","fix_valid":false,
 "received_time_utc":"2026-12-01T10:20:02Z","consent_state":"shared"}
```

Sharing withdrawn (removes the position and, by default, the stored history):

```json
{"schema_version":"m17link.location.v1","source":"sdr-rsp1a","callsign":"SIM-A01",
 "received_time_utc":"2026-12-01T10:30:00Z","consent_state":"withdrawn"}
```

More: [`station_map/examples/events.jsonl`](../../station_map/examples/events.jsonl) (synthetic, includes a
duplicate, a no-fix and a withdrawal). Check a file without storing anything:

```bash
python -m m17link_station_map validate station_map/examples/events.jsonl -v
```

## 7. Versioning

`schema_version` is checked exactly. A compatible addition (new optional field) keeps `v1`; producers that
send it to an older map get `unknown_fields` warnings, not rejections. A change of meaning or of a required
field is `m17link.location.v2`, and the map would accept both during a transition. The export format
`m17link.station-map.export.v1` contains `v1` events unchanged, so an export can be re-imported.
