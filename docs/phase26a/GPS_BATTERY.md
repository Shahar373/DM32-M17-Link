<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: GPS and battery

## Battery

| Key | Source | Notes |
|---|---|---|
| `dd.batt_mv` | the radio view's `battery_mv` | Accuracy against a meter: hardware test D1 (NOT TESTED) |
| `dd.batt_pct` | the radio view's `battery_pct` | The board's voltage curve, not a capacity estimate; 0 can also mean unknown there |
| `dd.batt_level` | the radio view's `battery` | 0 ok, 1 low, 2 critical: the same levels as the radio's own warnings |
| `dd.charging` | none | **Unsupported**: `hal_power_t` has no charge state, so it is always `-` |

On a board without a battery (`board_has_battery()` false) all four are `-`. Crossing into low or critical records one
`BATT` entry in the error log per crossing.

## GPS

| Key | Source |
|---|---|
| `dd.gps_present` | `board_has_gps()` |
| `dd.gps_enabled` | `position_gps_enabled()` (the user's setting) |
| `dd.gps_running` | `board_gps_running()` (receiver powered and read) |
| `dd.gps_fix`, `dd.gps_sats` | `position_gps()`: fix flag and satellite count |
| `dd.gps_fix_age_ms` | now − the last fix's time from `position_fix()` |
| `dd.nmea_bad` | `board_gps_counts()`: sentences that failed their checksum or parse |

**No coordinates leave the provider.** `position_gps()` returns a position; the provider copies only `fix`, `sats` and
`mode` and drops the rest. Latitude, longitude, altitude, speed and time are never in the snapshot, the debug-link
text, the JSON or the dashboard (`gps.coordinates: "never collected"`). Nothing is stored, so there is no location
history. Hardware test E3 checks this on a real radio.

A rise in `nmea_bad` between two snapshots is added to the error log as a `GPS` info entry (code 1), counted by the
number of new bad sentences.

## Screen

Battery, Battery level, Battery warning, Charging, GPS (Not fitted / Off / On / On, no data), GPS fix, Satellites,
Fix age. See [SYSTEM_INFO.md](SYSTEM_INFO.md).
