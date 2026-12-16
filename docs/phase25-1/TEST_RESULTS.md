# Phase 25.1: test results

**Labels:** HOST and SIMULATION (local Linux run, Python 3.11, gcc); CI results are in [CI_REPORT.md](CI_REPORT.md).
No test used hardware, a serial port, a microphone, RF, or real Telegram credentials.

Runner: `tools/phase25_1/run_regression.sh <out> [fw-tree]`. It runs each Python suite in its own pytest process
(the suites' `conftest.py` modules share a name), writes one log per suite and `summary.tsv`, and marks a suite
NOT RUN when its prerequisite (a prepared firmware tree) is missing. Source: the local rehearsal branch (develop + the
four PRs + the Phase 25.1 fixes, commit `37f147b`, whose tree is identical to `164edc6` on the integration branch);
firmware tree: pristine pinned RadioFoundry with all overlays.

## Summary

| Suite | Result | Passed | Skipped | Failed |
|---|---|---:|---:|---:|
| ctest (core C library) | PASS | 15 | 0 | 0 |
| tests/gateway | PASS | 105 | 0 | 0 |
| tests/home_station | PASS | 145 | 0 | 0 |
| tests/station_map | PASS | 157 | 0 | 0 |
| tests/system | PASS | 50 | 0 | 0 |
| tests/sdk | PASS | 313 | 3 | 0 |
| tests/sdr | PASS | 114 | 1 | 0 |
| tests/integration | PASS | 124 | 6 | 0 |
| tests/tools | PASS | 149 | 1 | 0 |
| tests/memory | PASS | 30 | 6 | 0 |
| tests/firmware_validation | PASS | 27 | 1 | 0 |
| tests/storage (pytest) | PASS | 40 | 0 | 0 |
| four apps in one process | PASS | 457 | 0 | 0 |
| audio-lab (pytest) | PASS | 207 | 0 | 0 |
| audio-lab selftest (offline, full mode) | PASS | 13 | 0 | 0 |
| storage C library under ASan/UBSan (ctest) | PASS | 15 | 0 | 0 |
| messenger C tests (m17l_conv, conversations, search, quick replies, 19B storage adapter) | PASS | 1402 checks in the adapter test, all others 0 failed | – | 0 |
| tests/messenger-ui (133 flows + gallery, in 2 pytest cases) | PASS | 2 | 0 | 0 |
| tests/home-e3 (`M17LINK_REQUIRE_SIM=1`) | PASS | 29 | 0 | 0 |
| case-insensitive path collisions | PASS | 2932 paths | – | 0 |
| documentation links | PASS after the Phase 25.1 documents were completed (the interim run found 8 links to documents not yet written) | – | – | – |
| dashboard is current (`make_project_dashboard.py --check`) | PASS | – | – | – |
| adiag fuzz (`adiag_fuzz 1604 200`) | PASS | 40,000 calls (100 iterations); CI runs 200 | – | 0 |
| Phase 25.1 combined gallery (simulator checks) | PASS | 120/120 screens | – | 0 |

Not run locally: `tests/studio` GUI tests need PySide6 (skipped below); Windows jobs (MSVC, MinGW, Windows
labs) ran only in CI.

## Every skipped test and why

| Suite | Count | Reason | Acceptable? |
|---|---:|---|---|
| sdk | 3 | Python module `bidi` not installed (`test_bidi.py:48`, `test_m17h_diff.py:70,94`) | yes; CI installs it |
| sdr | 1 | Windows ACL check (`icacls`) on Linux | yes; runs on Windows CI |
| integration | 6 | PySide6 not installed (Studio GUI tests) | yes; CI `apps` jobs install it |
| tools | 1 | `test_phase9_kit.py:30` expects the tree at `firmware/_work/pr` | yes; the firmware CI job has it |
| memory | 6 | B00/B18/B19 memory builds not measured locally (`tools/memory/build_matrix.sh`) | yes; measurement job, not a gate |
| firmware_validation | 1 | `test_fwval.py:157` expects the tree at the default path | yes; the firmware CI job has it |

## Phase 25.1 regression tests added

| Test | Checks | Fails before the fix? |
|---|---|---|
| `tests/home-e3` case `entry_during_rx` | typed frequency digits stay visible while an M17 stream is received | yes |
| `tests/home-e3` with `M17LINK_REQUIRE_SIM=1` | the suite fails instead of skipping when the simulator cannot be built | – (CI policy) |
| `test_phase19b_store.c` `test_legacy_dst_and_many_stations` | "not recorded" destinations stay unknown; more than 255 stations reload | yes |
| `test_phase19b_store.c` `test_contract_m17a` | the 18B contract reads the 19B adapter's store: flags, Everyone at 1, new ids above the adapter's, deletion, META 4 floor, broadcasts after restart, Hebrew search after restart, `sends == 0` | yes (id clash) |
| `tools/repo/check_case_collisions.py` | no two paths differ only by case (or Unicode normalisation) | – |
| `research/audio-lab/phase25-1/adiag_fuzz.c` | random input to every adiag entry point under ASan/UBSan, no crash or out-of-range value | – |

## Flaky tests

None observed. The sdk suite is the slowest (5 min 24 s) because of timing-based retry tests, all of which
passed. The adiag fuzz at its default 20,000 iterations takes too long for CI and was not flaky; CI uses 200.

## Endurance

See [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md) and [PERFORMANCE.md](PERFORMANCE.md). The full campaign is
separate from the regression and from CI.
