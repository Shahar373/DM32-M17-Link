<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 6 (maps, navigation, telemetry, RF lab)

- **Branch:** `feature/fp31-mapping-analytics`, from `d3c3c1765c9409cd538b83d01c34d2c4c1d8a334`. No pull request
  opened.
- **Done** (HOST TESTED on SYNTHETIC or SIMULATION data): measurement model, statistics and export; lab store, API and
  event recorder; Hebrew RTL map, graphs, events, replay, comparison and SDR views; passive SDR providers; offline map
  package status and licence metadata; field protocol. Details: [README](README.md).
- **Not done / blocked:** the API and page are not mounted in the gateway (requests [001](requests/001-mount-lab-api.md),
  [002](requests/002-web-shell-route.md)); no radio receive counters ([003](requests/003-radio-counters.md)); no tile
  package is shipped; Studio integration is S2's.
- **Tests run** (2026-12-24, HOST x86_64):

  | Command | Result |
  |---|---|
  | `python -m pytest -q -m "not endurance" tests` (in `gateway/`) | 1040 passed, 14 skipped |
  | S6 gateway tests alone, after the last change to the range rules | 50 passed |
  | `python -m pytest -q tests/station_map` | 176 passed |
  | `python -m pytest -q tests/sdr` | 173 passed, 2 skipped |
  | `python -m pytest -q tests/sdk` | 549 passed, 4 skipped |
  | `python -m pytest -q tests/fp31` | 30 passed |
  | `tools/station_map/lab_screens.mjs` against the preview server | all checks passed |

  The full gateway run started before the last range-rule change and its two tests; those were run separately.
  `tests/home_station` and `tests/system` were not run.
- **Contracts changed:** none. `m17link.lab.record` v1 is new; `fp31.linkq` is emitted as specified.
- **Integration requests:** 001, 002 (S4), 003 (S3, S4).
- **Hot files touched:** none. `station_map/m17link_station_map/mbtiles.py` (S6) gained a `license` field.
- **Hardware checks needed:** the recorder against a real DM32 event stream; RSP1B provider with the device on Windows
  and on the Pi 5, alone and beside the gateway; CPU, memory and disk on the Pi; the map with a real tile package on
  a phone; the field protocol.
- **Next step:** S4 applies 001 and 002, then a dry run of the field protocol.
