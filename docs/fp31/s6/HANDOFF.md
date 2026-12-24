<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 6 (maps, navigation, telemetry, RF lab), phase 2

- **Branch:** `feature/fp31-mapping-analytics`, from `d3c3c1765c9409cd538b83d01c34d2c4c1d8a334`. Phase 1 head
  `b127bc80bcb37308924a995d3995113c951aa808`. No pull request opened.
- **Status:** HOST TESTED on SYNTHETIC or SIMULATION data. **Not approved for production integration or hardware
  acceptance.** No radio, SDR, RF, Pi or field result.
- **Phase 2 done:** IMBE 4400 as primary baseline; position confidence; log reconciliation and field sheet; offline map
  package check and tile screenshots (real demonstration package and synthetic grid); S5 simulated-results view; Hebrew
  printable report; storage limits, retention and host benchmark; `build(ctx)` for S4's loader. Details:
  [README](README.md).
- **Tests run** (2026-12-24, HOST x86_64, Python 3.13):

  | Command | Result |
  |---|---|
  | `python -m pytest -q -m "not endurance" tests` (in `gateway/`) | 1084 passed, 14 skipped |
  | `python -m pytest -q tests/station_map` | 177 passed |
  | `python -m pytest -q tests/sdr` | 173 passed, 2 skipped |
  | `python -m pytest -q tests/sdk` | 549 passed, 4 skipped |
  | `python -m pytest -q tests/fp31` | 30 passed |
  | `python -m pytest -q tests/system` | 50 passed |
  | `python tools/repo/check_links.py` (before this file's last edit) | 0 broken |
  | `tools/station_map/lab_screens.mjs`, real and synthetic background | all checks passed |
  | S4 loader, isolated merge with `bd4a6ab`: a temporary test (roles, recorder, broken database), S4 extension tests, S6 tests | 28 passed |
  | the same merge: front-end typecheck, build, `/lab` in the shell | passed, no page errors, no external requests |

  `tests/home_station` was not run. The S4 integration test lives only in the temporary worktree.
- **Tests changed because behaviour changed:** the field-plan test (now 3 baselines, rotating, 192 runs) and the map
  test (`joined` replaced by class and uncertainty). No assertion was removed without a replacement.
- **Contracts:** none changed. `m17link.lab.record` v1 gained optional `tx_id`, `tx_seq`, `tx_boot`, `traffic`,
  `heard`, type `attempt` and metrics `words_correct`, `words_total`. A Phase 1 reader refuses the new type and metrics.
- **Requests:** 001, 002 met by S4's infrastructure; open: [003](requests/003-radio-counters.md) (S3),
  [004](requests/004-s4-lab-config.md) (S4), [005](requests/005-s7-docs-and-ci.md) (S7).
- **Hardware checks needed:** the recorder against a real DM32 event stream including IMBE calls; RSP1B alone and beside
  the gateway; [Pi 5 measurements](PI5_RESOURCES.md); a licensed detailed map package of the test area; a dry run of
  the field protocol.
