<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Phase 16.1 (firmware stabilization)

- **Branch and last commit:** `fix/firmware-stabilization`. The last commit is the one that adds this file. PR:
  [Shahar373/DM32-M17-Link#5](https://github.com/Shahar373/DM32-M17-Link/pull/5) → `develop`, left open for review.
- **Done:**
  - Stack headroom: overlay 0600. ui 416 → 640 B, dmrrf 76 → 396 B (integration), 436 B (lean). STATIC.
  - `m17_stack` read-only view section: overlay 0601, with a host test (also under ASan and UBSan). BUILD and HOST.
    **NOT HARDWARE VERIFIED.**
  - RAM: −600 B from the private `radio_view_t` and the CSMA record in `.data`. BUILD.
  - 20/20 profiles build with 0 warnings. 5 profiles are reproducible across two clean clones. BUILD.
  - Feature preservation matrix: 18 mandatory features, lean exclusions. STATIC.
  - UI regression: 102 simulator runs, layout check, menu audit, offline gallery. SIMULATION.
  - Windows/Linux toolkit `tools/firmware-validation/` (read-only allowlist) and the Hebrew guide. HOST and SYNTHETIC.
  - External flash audit and Phase 18 requirements. STATIC, design only.
  - Two tool bugs fixed, each with a regression test: the matrix lost the RAM figure when ld printed KB, and the
    toolkit read the static free figure as the runtime minimum.
- **Not done or blocked:**
  - Anything on a radio. The owner runs it with [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md).
  - experimental ui is 628 B (12 B short of 640 B). That is an owner decision.
  - The application suites (gateway, home_station, station_map, sdr) were not run, because they belong to 16.2.
- **Tests run:** see [TEST_RESULTS.md](TEST_RESULTS.md).
- **Contracts changed:**
  - New debug link view section 49 `m17_stack`, schema 1. It is additive: older clients ask for sections by name and
    are not affected.
  - No settings, codeplug, KISS, HTTP or protocol change.
- **Integration requests:** [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md). CI jobs for `tests/firmware_validation`
  and `feature_matrix.py`, STATUS and CHANGELOG lines.
- **Hot files touched:**
  - `firmware/scripts/build_profiles.sh` (two switches, a link check)
  - `firmware/stack_floors.json` (raised)
  - `tools/fwmatrix/profile_matrix.py` (parser fix)
  - `firmware/rf_tree/core/m17link/m17link_rf.c`
  - `firmware/rf_tree/core/radio/m17link_csma_diag.c`
- **Hardware checks needed before this can be called validated:** [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md)
  sections A-C. The key ones are the `m17_stack` reading after boot and after load (B1-B7), and no crash report.
- **Next step:** the owner reviews PR #5 and runs the supervised checklist on `m17link-lean`. If every task reads PASS,
  the stack margin can be called hardware verified for that profile.
