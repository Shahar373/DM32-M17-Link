<!-- SPDX-License-Identifier: MIT -->
# Evidence categories, test matrix and gates

2026-12-24.

## Categories

A result carries exactly one; a higher one is never inferred from a lower one.

| Category | Meaning |
|---|---|
| IMPLEMENTED | code exists; nothing else claimed |
| BUILD VERIFIED | built; gates named |
| HOST TESTED | real code executed on a computer |
| SIMULATED | against a model of the radio, channel or service (includes synthetic signals) |
| OWNER-REPORTED HARDWARE | the owner says so; no session saw evidence |
| INDEPENDENTLY HARDWARE VERIFIED | recorded evidence (logs, hashes, captures) checked by someone other than who ran it |
| FIELD VERIFIED | under real operating conditions, with conditions recorded |
| FAILED | run and did not meet the criterion |
| BLOCKED | cannot run; the blocker is named |
| NOT TESTED | not run |

## Baseline run (HOST / SIMULATION)

Run for Phase 0 in a cloud container (Ubuntu, x86-64, Python 3.13; **CI uses 3.11/3.12**, the Pi 3.11). Tree: the baseline commit
plus this package (documents, `tests/fp31`, `tools/fp31`, one CI step; no product code).

### Results

| Suite | Result |
|---|---|
| C build + `ctest` | pass |
| `tests/gateway` (Phase 10) | 105 passed |
| `gateway/tests`, not endurance (vehicle gateway; 4 processes) | 993 passed, **1 failed**, 12 skipped |
| `tests/home_station` / `station_map` / `system` | 145 / 175 / 50 passed |
| `tests/sdk` / `tools` / `sdr` | 549 (4 skipped) / 173 (1) / 164 (2) passed |
| `tests/integration` | 171 passed |
| `tests/hddata` / `datavoice` | 311 (2 skipped) / 161 (2) passed |
| `tests/device_diagnostics` | 83 passed |
| `tests/firmware_validation` / `memory` | 33 (1 skipped) / 33 (9) passed |
| `tests/fp3_kit` | 73 passed, **83 skipped** |
| `tests/fp3` | **not run: all 3 modules skipped** |
| `tests/fp31` + `memory` (after this package) | 63 passed, 9 skipped |
| links, case collisions, dashboard | pass |

- **FAILED once:** `gateway/tests/integration/test_api_hddata_trx.py::test_a_lost_final_report_is_asked_for` in the parallel run;
  passed 3 of 3 alone. Found in Phase 1: a defect of the test, fixed ([CI_COVERAGE](CI_COVERAGE.md#intermittent-failure-test_a_lost_final_report_is_asked_for)).
- **Skipped, and why:** everything that needs the pinned RadioFoundry tree or a built profile (`tests/fp3`, most of `fp3_kit`,
  9 in `gateway/tests`): that upstream repository is outside this session's access. Windows-only checks; unmeasured
  memory-matrix builds; optional audio backend.
- **First attempt, fixed by installing dependencies:** `fp3`, `hddata` (no `scipy`) and `integration` (no `libEGL`) failed at import.
- **Not run:** firmware builds and stack gate, `tests/system_integration` and `tests/conformance`, `tests/audio-lab`,
  `audio-selftest`, `preview`, `storage`, `messenger-ui`, `home-e3`, `e2e` with SP5WWP, sanitizers, Windows cross-build,
  frontend typecheck/build/browser tests, endurance, anything on hardware.

## Required regression

| When | What |
|---|---|
| every session push | CI of the branch; `tests/fp31`; ownership check |
| SDK or gateway change | `tests/{sdk,gateway,datavoice,hddata,system,integration}`, `gateway/tests`, `tests/system_integration` (with its guard) |
| web change | `typecheck`, `build`, `gateway/tests/browser/run.sh` with screenshots |
| map, SDR change | `tests/{station_map,sdr,home_station}` |
| firmware change | `tests/unit` (ctest), `tests/{fp3,fp3_kit,firmware_validation,device_diagnostics}` with RadioFoundry trees, UI simulator, stack gate |
| integration head | all of the above in CI, plus what `long.yml` does, by hand on a computer: the workflow cannot start today ([G-3](CI_COVERAGE.md#gaps)) |

## Reproducible build (firmware)

Two fresh trees at one commit give one SHA-256 (`tools/fp3/clean_build.sh`); record commit, profile, variables, pins, toolchain.
Older profiles stay byte-identical, or the difference is explained.

## Rollback evidence

Before a firmware candidate: program flash only write rehearsed to the previous image in the kit's simulation; on hardware, the
restored flash read back equal (NOT TESTED today for stock or FP2). Before a gateway release: upgrade and rollback with a
database copy.

## Hardware gates for FP3.1 integration

Merging host software needs no hardware. **Calling FP3.1 usable on the radios** needs: stages 0–3 of
[HARDWARE_ACCEPTANCE.md](HARDWARE_ACCEPTANCE.md) passed for the radio concerned; updater: one supervised install and one rollback
per radio; Gateway TX and PTT priority: stage 5. None is claimed today.
