<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: test results

Run on the session's Linux container, branch `feature/preview-ui`, with the RF tree prepared with all 40 overlays.
Labels: HOST (code on the host), SIMULATION (RadioFoundry's host simulator), BUILD (firmware images).
**No HARDWARE result exists.**

## New suite: `tests/preview` (71 tests, all pass)

```bash
M17LINK_REQUIRE_SIM=1 python -m pytest -q -p no:cacheprovider tests/preview
```

| Area from the brief | Tests | Evidence |
|---|---|---|
| Preview configuration | `test_preview_is_lean_plus_four_switches`, `test_preview_keeps_mandatory` (10), `test_preview_keeps_analog_dmr_gps`, `test_boot_screen_can_be_left_out`, `test_overlay_defaults_off`, `test_overlay_number_in_session_range` | HOST |
| No unintended change to other profiles | `test_other_profiles_unchanged` (every profile in `build_profiles.sh`) | HOST |
| Last heard correctness | `test_heard_logic` (C, under ASan + UBSan: ages, wrap, freshness, newest source, ties, nothing invented); `heard_*` cases | HOST, SIMULATION |
| E.3 rendering, missing measurements | `heard_none`, `heard_rx`, `heard_rx_vd`, `heard_after`, `heard_newest`, `heard_fresh_avg`, `heard_stale`, `heard_noavg`, `meter_missing` | SIMULATION |
| Mode selection | `mode_toggle`, `mode_home`, `he_mode` | SIMULATION |
| Keyboard navigation, menu accessibility | `menu_rows`, `open_chats`, `open_qr`, `open_stations`, `open_linkq`, `open_msgs`, `open_apps` | SIMULATION |
| Back / Cancel | `menu_back`, `menu_longback`, `open_qr` (Back to the M17 screen) | SIMULATION |
| Hebrew layout | `he_menu`, `he_chats_layout` (`m17a_layout=0`), `he_heard`, `he_splash` | SIMULATION |
| Messenger navigation | `open_chats`, `open_msgs`, `open_qr`, `no_send_*` | SIMULATION |
| No accidental sending | `no_send_editor`, `no_send_qr`, `test_new_screens_never_transmit` (no send or PTT call in the new code) | SIMULATION, HOST |
| Boot-screen limits | `splash`, `test_boot_screen_has_no_private_data` (no ID, callsign, codeplug, setting, delay or heap) | SIMULATION, HOST |
| Repeated transitions | `test_repeated_transitions`: 200 trips in and out, depth 0 each time | SIMULATION |
| Themes | `test_theme[dark]`, `test_theme[light]` | SIMULATION |
| Stress (short) | `test_short_stress`: 1,000 seeded actions in English and Hebrew | SIMULATION |

The suite builds the English and Hebrew simulators and fails if the compiler prints a warning.

## Stress campaign: 40,000 actions, 0 failures

ASan + UBSan, English and Hebrew, seeds 25 and 2026 ([PERFORMANCE.md](PERFORMANCE.md),
[data/stress_*.json](data/)).

## Existing suites

| Suite | Result | Evidence |
|---|---|---|
| RadioFoundry host tests with the overlays (`make -C firmware/_work/pr/tests/host`), including `run-m17l-preview` | pass (exit 0), 0 warnings | HOST, SIMULATION |
| UI flows (`make ... run-ui`) | pass (exit 0) | SIMULATION |
| Native library (`ctest`) | 15/15 | HOST |
| `tests/home-e3` | 29 passed | HOST, SIMULATION |
| `tests/messenger-ui` | 2 passed | SIMULATION |
| `tests/memory` | 30 passed, 6 skipped (need built images) | HOST |
| `tests/firmware_validation` | 28 passed | HOST |
| `tests/tools` | 150 passed | HOST |
| `tests/gateway` | 105 passed | HOST |
| `tests/home_station` | 145 passed | HOST |
| `tests/station_map` | 157 passed | HOST |
| `tests/system` | 50 passed | SIMULATION |

The container first lacked `fastapi`, `pyserial`, `PySide6` and `libEGL`; the application suites errored on import
until they were installed as CI installs them. No test was skipped or changed to pass.

## Firmware builds

Eleven configurations, 0 warnings, every stack gate PASS ([MEMORY_REPORT.md](MEMORY_REPORT.md)). Preview built three
times (matrix and two clean worktrees) with the same SHA-256.

## Defects found by the tests

KI-25B-1, KI-25B-2 and KI-25B-3 ([KNOWN_ISSUES.md](KNOWN_ISSUES.md)), all fixed. The campaign was run again after
the fixes; the results above are from that run.
