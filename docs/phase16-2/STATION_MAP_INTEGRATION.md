# Phase 16.2E: Station Map integration

## One action from Studio

`Open Station Map` on Studio's start page starts the map if needed (simulation: the demo with synthetic stations;
real: `serve`, real sources only), waits for its health check and opens the browser. In simulation the map shows the
**SIMULATION** label in the header and a SIM tag on every simulated station (screenshots 14, 19). If the map already
runs (started elsewhere) it is used and left running. Discovery: Studio finds the map by its health schema on the
configured port; the Home Station links to it through `--station-map URL`.

## Required scenarios and where they are verified

All HOST/SIMULATION (synthetic reports). `tests/station_map` = 157 tests on this branch, plus the system scenarios.

| Scenario | Expected | Verified by |
|---|---|---|
| Multi-channel | one marker per station across channels | `test_channel_change_updates_the_same_marker`, `test_snapshot_has_one_entry_per_station_across_many_channels`, e2e s07 |
| Multi-receiver | duplicates from two receivers merged | `test_multi_receiver_duplicate_is_merged`, `test_duplicate_without_any_identifier_from_two_receivers`, `test_receiver_change_updates_the_same_marker`, e2e s06, s08 |
| Restart | stations and dedupe survive; only active stations loaded | `test_duplicate_detected_after_restart`, `test_restart_loads_only_active_stations`, `test_restarted_simulator_is_not_taken_for_duplicates`, e2e s12; endurance map restarts every 20 min |
| Delayed report | shown with its real age, not "current" | `test_delayed_report_shows_its_real_age`, e2e s17; endurance 3 % late events |
| Duplicate | stored once | `test_dedupe_memory_is_bounded_and_database_still_catches_duplicates`, e2e s25; endurance 10 % duplicates |
| GPS loss | last valid position kept and marked | `test_no_fix_keeps_last_valid_position_and_marks_it`, `test_coordinates_without_valid_fix_are_discarded`, e2e s16; endurance 2 % no-fix |
| Manual input | operator import (JSONL/JSON/CSV) validated like live input | `test_ingest_jsonl_and_invalid`, `test_replay_adapter_relabels_and_counts_bad_lines` |
| Missing timestamp | never guessed; never "current" | `test_naive_timestamp_is_not_guessed`, `test_position_without_fix_time_is_never_current`, `test_vd_event_has_no_invented_fix_time`; endurance 2 % without fix time |
| Out of order | marker never moves back | `test_out_of_order_never_moves_marker_back`, e2e s18 |
| Sharing disabled / consent | position discarded; withdrawal removes history | `test_position_without_consent_is_discarded`, `test_withdrawn_consent_removes_position_and_history`, `test_sharing_off_and_confirmation`, `test_sharing_off_after_restart`, e2e s22 |
| Invalid coordinates | rejected, counted | `test_invalid_coordinates_rejected`, `test_invalid_input`, e2e s19; endurance 1 % invalid |
| Missing tiles | placeholder tile, no error | `test_missing_tile_and_out_of_range`, e2e s24 |
| Offline / MBTiles | works without network | `test_tiles_and_maps`, `test_tile_folder_conversion*`; demo map bundled |
| History / replay | stored, simplified, replayable | `test_history_delete_and_simplify`, `test_retention_prunes_old_history`, `test_replay_adapter_realtime_pacing`; screenshot 18 |
| Hebrew / RTL | complete strings, mixed-script values in `<bdi dir="ltr">` | e2e s30 (both), screenshot 19; 16.2 adds archive strings in both languages (key sets compared) |
| No duplicate markers | one marker per station id | `test_demo_into_engine_one_marker_per_station` |
| Station retention (K18) | archive after 30 days, favorites never, restore | `tests/station_map/test_k18_retention.py` (12); screenshots 16, 17 |

## CSP

Unchanged. The map's `Content-Security-Policy` is still checked by `tests/station_map/test_server.py`
(`frame-ancestors` only for the configured Home Station origin, no `javascript:`). The new archive UI uses the
existing `api()` helper and DOM APIs only; no inline script, no new origin.

## Not verified

Real receivers, real GPS and two real radios: Phase 16 HARDWARE_CHECKLIST, unchanged.
