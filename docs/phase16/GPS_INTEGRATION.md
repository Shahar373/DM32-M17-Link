# Phase 16D: location / GPS integration

One contract, **`m17link.location.v1`** ([LOCATION_SCHEMA.md](../station-map/LOCATION_SCHEMA.md)), now produced by
the SDR decoder, the gateway and the Studio adapter, and consumed by the Station Map and the Home Station. All data
in tests is synthetic. **Nothing here was checked on a radio with a real GPS fix** (see HW-F5…F7, HW-S3 in the
[hardware matrix](../release/HARDWARE_VALIDATION_MATRIX.md)).

## 1. Rules and where each is enforced

| Rule | Firmware | Host | Test |
|---|---|---|---|
| Sharing is OFF after every reboot | `m17l_msgr.c`: `share_location` never stored, forced false on load (also for settings written earlier with the bit set) | – | `tests/unit/test_m17l_location.c` |
| Coordinates between −1° and 0° keep their sign | `m17l_vd_coord_text()` writes the sign apart from the integer part | SDK `struct >i` (always signed) | unit test (−0.5), `test_contact_location_v1_uses_the_report_time` |
| A missing fix is never shown as fresh | radio: only a fresh GPS/host fix is shared | Map: `no_fix` outcome; Home Station: fresh only with a valid fix ≤ `location_fresh_s`; v1 has no fix time → never better than "recent" | s16, s17, s21 |
| A typed-in (manual) position is never shown as GPS | `g_location()`: a fixed position is not sent (v1 cannot say "not GPS") | format B carries `src=fixed` → `fix_valid=false`; Home Station pill "typed-in" | `tests/sdr/test_location.py`, `test_hs_locations.py` |
| No position derived from RSSI | – | no component computes positions from signal or from the receiver's location | `test_signal_strength_never_becomes_a_position` |
| No export without explicit confirmation | – | Home Station `stations-export?include_locations=true` only after a confirm dialog, audited (`stations.export.locations`); Station Map: a confirm dialog, and the server refuses an export without `confirm=true` (400) | `test_hs_locations.py` |
| Consent withdrawn hides the position | – | Map `withdrawn` → `sharing_disabled`, no position | s22 |
| Older report never replaces a newer one | – | Map `late`; Home Station moves `loc_*` only forward in time | s18 |
| A position is dated by its own report | – | gateway `contacts.loc_at` (schema v4); Studio `from_contact()` uses `Contact.loc_heard` | gateway and Station Map tests |

## 2. Formats

| Format | Where | Status |
|---|---|---|
| VD location v1 (11 bytes `>iihB`: lat, lon ×1e7, altitude, ambiguity) | radio ↔ everything | in use |
| VD location v2 / **format B** (16 bytes: + fix time, source) | C behind `M17L_VD_LOC_V2` (no profile defines it); SDR `[location] format_b`; SDK `encode_vd_location_v2` | **simulation and host tests only**, off by default; documented in [M17LINK_VD.md §1.1](../protocol/M17LINK_VD.md) |
| META GNSS (LSF meta, validity bits) | upstream firmware, SDR, SDK | kept; no fix → no position |
| `m17link.location.v1` event | JSON | `event_id = vd:CALL:id:<30 s window>` lets two receivers agree on one event |

## 3. Producers and consumers

| Component | Role | Change in Phase 16 |
|---|---|---|
| SDR decoder | producer | `LocationReport`, `LOCATION` session event with `location_v1`, optional `[location] jsonl` output, `station_id` |
| Gateway | producer | `contacts.loc_at`, `location_v1` per contact (no fix time, received time) |
| Studio adapter | producer | `from_contact()` (only after a report, dated by it) |
| Station Map | consumer | unchanged engine; source must be allow-listed (`allowed_sources`) |
| Home Station | consumer | `locations` table, Station Directory column and pills, history API, link to the map; off by default |

## 4. Scale

1000 stations × 20 reports: map ingest about 13,600 events/s, Home Station about 28,000 records/s on x86
([PERFORMANCE.md](PERFORMANCE.md)). Repeats are flagged and none is stored twice at any scale.

## 5. Not done / open

- Real GPS on the DM32 with lean or integration: HW-F5…F7.
- Format B on the air: needs a firmware profile decision and a two-radio test; stays off.
- Station Map inside Studio (`EmbeddedStationMap`) is an adapter contract; Studio's code does not call it yet.
