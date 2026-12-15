# Phase 16.2: test results

Label: **HOST** (Linux x86-64 container, Python 3.12.3), run on 2026-12-15 on the branch head after the code changes
(docs-only commits follow). The endurance runs were using the CPU at the same time, so durations are longer than
usual. Windows and ARM64 results come from CI (see [CI_REPORT.md](CI_REPORT.md)).

## Local suites (each in its own pytest process)

| Suite | Result | Time |
|---|---|---|
| `tests/gateway` | 105 passed | 1 min 51 s |
| `tests/home_station` | 145 passed | 1 min 20 s |
| `tests/station_map` | 157 passed | 7 s |
| `tests/system` | 50 passed | 24 s |
| `tests/integration` | 160 passed, 3 skipped | 34 s |
| `tests/sdk` | 312 passed, 3 skipped | 5 min 24 s |
| `tests/tools` | 146 passed, 1 skipped | 1 min 14 s |
| `tests/sdr` | 114 passed, 1 skipped | 1 min 12 s |
| `tests/memory` | 16 passed, 6 skipped | < 1 s |
| **Total** | **1205 passed, 14 skipped, 0 failed** | |
| C unit tests (`ctest --test-dir build`) | 15 / 15 passed | < 1 s |

Skips are environment conditions that existed before 16.2 (hardware-only or tool-missing cases), unchanged by this
branch.

## K13: the four application suites in ONE process

`python -m pytest -q -p no:cacheprovider tests/gateway tests/home_station tests/station_map tests/system`
→ **457 passed** (= 105 + 145 + 157 + 50, so no test is lost or shadowed by a conftest collision). CI runs the same
step in `apps` (3.11 and 3.12).

## Tests added in 16.2

| File | Tests | Covers |
|---|---|---|
| `tests/tools/test_ci_policy.py` | 5 | no binary upload in `ci.yml`; evidence JSON |
| `tests/sdr/test_location.py` (`*_ir7`) | 3 | IR-7 `repeat` through `make_source()`; one session per soak |
| `tests/gateway/test_k12_legacy_tokens.py` | 6 | K12 grace period, deadline survives restarts, restored v4 backup |
| `tests/station_map/test_k18_retention.py` | 12 | K18 archive, restore, favorites, simulated deletion, revival |
| `tests/system/test_studio_services.py` | 13 | K11 service manager: start order, health, foreign process, port taken, stop only own |
| `tests/integration/test_studio_hub.py` | 4 | Studio start page states, Hebrew details |
| `tests/sdk/test_devlock_portable.py` | 14 | lock paths with space/Hebrew, dead holder, wait timeout, binary owner record |
| `tests/tools/test_apps_launcher.py` | 16 | operator launcher commands, env overrides, dry-run install |
| `tests/tools/test_pi_validation.py` | 1 (end-to-end) | interrupted run, resume, summary, no leftover demo |
| `tests/tools/test_systemd_units.py` | 6 | hardening of every unit |
| `tests/home_station/test_api_json_fast_path.py` | 2 | fast-path responses equal the old ones |

Every regression test for a fixed defect was checked to fail on the old code where the old code could still run
(IR-7: 3 sessions instead of 1; K7: old `ci.yml` rejected).

## Not tested here

Real radio, SDR, serial port, Telegram, Raspberry Pi, an end user's Windows PC: see
[HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md).
