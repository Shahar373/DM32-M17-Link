<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 6 (maps, navigation, telemetry, RF lab), final integration

2026-12-25. Against **`fp31-contracts 3`** as on `integration/field-preview-3.1` at `1c8de324`.

- **Branch:** `feature/fp31-mapping-analytics`, from `d3c3c1765c9409cd538b83d01c34d2c4c1d8a334`. No pull request opened.
- **Code:** the review fixes are the last code commit; the branch head is the SHA to merge.
- **Evidence:** HOST, SIMULATION and SYNTHETIC only. No radio, SDR, RF, Raspberry Pi or field result. Phase 2 was
  accepted as host-tested; nothing here is production or hardware acceptance.

## Since Phase 2 (`cf20563`)

- S7 request 001 (`docs/fp31/s7/requests/001-s6-ack-race.md` on the integration branch): S7's patch applied unchanged, and
  `sdr/tests/offline_integration/test_gateway_ack_race.py` reproduces the race without load or timing. With a 60 ms
  slower transmission the old wait conditions fail 4 tests and the new ones pass. Removing `continue-on-error` is S7's.
- **Privacy defect found and fixed:** `GET …/replay` showed coordinates of a station that refused sharing. It is in
  `cf20563` and earlier; the web page does not call that route. A test now asks every read route with sharing refused.
- [PILOT_PROTOCOL.md](PILOT_PROTOCOL.md): a 46-transmission first pilot, not approved and not run.

## S7's review of `cf20563e`

| Finding | State |
|---|---|
| S6-1 range claim from missing data | fixed: every declared checkpoint is a point, legs add up, nothing beyond an unmet or undecided one is established |
| S6-2 recorder could stall the gateway | fixed: bounded queue and writer thread, read connection, views encoded off the loop, no overlapping polls, counted drop. A deterministic test fails on the old code (1 s wait). With 50,000 records in-process: loop lag p95 22 ms, `on_event` max 0.8 ms (x86). S7's polling reproduction was not rerun; no Pi |
| S6-3 replay showed hidden coordinates | fixed (`d24c1e06`) |
| S6-4 unknown transmissions left the denominator | fixed: no rate while unknown, bounds instead; text ranges count unknown and pending as lost before "met" |
| S6-6 simulated event stored as HARDWARE | fixed |
| S6-10 restarted experiment could be purged | fixed |
| S6-12 stale 120 s vs 60 s | README corrected to the code (60 s) |

### Field-evidence findings (2026-12-26)

All fixed on the branch at `255c225b`, HOST/SYNTHETIC. S7 had reviewed only S6-5 and S6-9 when this was written; field
use waits for the review of the rest. Each has a test that fails on the code before the fix.

| Finding | Fix | Test |
|---|---|---|
| S6-5 running CRC total became an event per reading | `bf31b844` | `test_fp31_s6_counters.py` |
| S6-9 bad import values broke views | `56ae7c2b` | `test_fp31_s6_import_validation.py` |
| S6-7 / S8-27 one message set a clock with uncertainty 0 | `191a67d5` | `test_fp31_s6_clocks.py`, `test_correlate_evidence.py` |
| S6-8 / S8-25 voice interval too narrow | `fa42f841` | `test_fp31_s6_small_samples.py` |
| S8-26 radio and SDR counted as two deliveries | `7134a91f` | `test_fp31_s6_receivers_and_labels.py` |
| S8-28 exports lost the label and cut silently | `bf9f45e4`, `fa562330`, `77eae5b1` | the same |
| S8-29 simulated stored as hardware | `58e6a9a4` | `test_fp31_s6_import_label.py` |
| S6-11 / S8-29 damaged map packages | `e6811b58` | `test_mbtiles_damaged.py` |
| S6-13 unseen SDR restart | `eac973a9` (stated in the SDR tab) | – |
| G-16 screen check without S5 results | `d88f67a2`, `7d1ece8c` | `test_fp31_s6_research_optional.py`, `lab_screens.mjs` |

Open: S8-22 (four location switches, [LOCATION_POLICY](../LOCATION_POLICY.md)), S6's part. The station track's GPX
name is still the callsign (simulation is in its description), because `test_location.py` expects that.

Runs at `255c225b`: `station_map` 195, `sdr` 178 (2 skipped), `home_station` 145, `fp31` 100, `sdk` 554 (4 skipped),
`system` 50, `sdr/tests/offline_integration` 73, `hddata` without `test_wire.py` 268 (no scipy here); gateway not
endurance 1372 passed, 16 skipped, 1 failed: `test_hddata_pin.py` (`hddata` changed on the integration branch without
its pin). CI on this head was not checked.

## Branch runs after the review fixes

`gateway/tests` not endurance: 1092 passed, 14 skipped (before the last added test, which passes in the S6 run).
`station_map` 177, `sdr` 173 (2 skipped), `sdk` 549 (4 skipped), `fp31` 30, `system` 50,
`sdr/tests/offline_integration` 73, front-end typecheck and build: passed. The trial merge table below was run on the
tree **before** these fixes; after them only the S4 and S6 tests were rerun on a new merge.

## Trial merge with `1c8de324` (temporary worktree, never pushed)

No conflicts.

| Run on the merged tree | Result |
|---|---|
| `gateway/tests`, not endurance | 1107 passed, 14 skipped, 1 failed: `test_oldsdr_tool`, caused by the run's `PYTHONPATH`; its file passes (4 of 4) without it |
| `tests/station_map` · `sdr` · `sdk` | 177 · 173 (2 skipped) · 552 (4 skipped) passed |
| `tests/fp31` · `system` | 66 · 50 passed |
| `sdr/tests/offline_integration`, real gateway, no skips | 73 passed |
| front end: typecheck and build | passed |
| S4's loader with `lab` and `maps`: roles, CSRF, events (a temporary test), S4 and S6 tests | 43 passed |
| Python 3.11 syntax of all tracked files; relative links | 0 errors; 0 broken |

## Contracts revision 3

| Contract | State |
|---|---|
| C1, C2 identity | callsign and optional `device_id`; the lab binds no radio |
| C10 link mode | the enum's ids. `imbe_4400`→`hd_live`, `codec2_3200`→`m17_3200`, `codec2_1600`→`m17_1600`. `auto` is only accepted as a requested value; nothing selects. The `voice`/`data` availability states of C10 are **not** produced |
| C11 link quality | `fp31.linkq` with kind, direction, source, `measured_at`; absent stays null with a reason. Stale marking by `max_age_s` is left to the reader |
| C12 delivery | only `ACKNOWLEDGED` is delivery; `DELIVERY_UNKNOWN` apart |
| C13 position and privacy | per-station switch on map, export and replay; coordinates off by default in exports; nothing is sent anywhere |
| C15 web | viewer reads; admin, CSRF and audit on changes, through S4's dependencies; no route leads to RF; no new port |
| C16 events | the lab only listens. Its HTTP errors are `{error, detail}` like the rest of the gateway API, not C16's `{code, detail, retryable, outcome}` |
| database, config | no gateway migration, no TOML section; own file `<data_dir>/lab.sqlite3` |
| C3, C5–C9, C14 | not touched |

Research identifiers stay apart from production ones: S5's algorithms are shown as `SIMULATED`, and its "Codec2 1600"
is labelled a research frame, not the radio's M17 1600.

## For the integration session

1. Merge after S4's loader (already there). No file outside S6 is changed.
2. Run `sdr/tests/offline_integration` once, then remove `continue-on-error` if you wish (your file).
3. The gateway's lab menu entry is in the advanced view only.
4. Open requests: [003](requests/003-radio-counters.md) (S3), [004](requests/004-s4-lab-config.md) (S4),
   [005](requests/005-s7-docs-and-ci.md) (S7).

## Hardware checks still needed

The recorder against a real DM32 event stream including IMBE calls; RSP1B alone and beside the gateway;
[Pi 5 measurements](PI5_RESOURCES.md); a licensed detailed map package of the test area; the
[pilot](PILOT_PROTOCOL.md), after the owner's approval.
