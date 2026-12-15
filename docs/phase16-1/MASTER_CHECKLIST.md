<!-- SPDX-License-Identifier: MIT -->
# Phase 16.1 master checklist

Branch `fix/firmware-stabilization` from `develop` @ `4f93987`. Software only: nothing was flashed, no serial device
was opened, and nothing transmitted. Result kinds: BUILD, HOST, SIMULATION, STATIC ANALYSIS, HARDWARE (none).

| # | Item | State | Evidence |
|---|---|---|---|
| 0 | Branch, toolchain (csky-elf-gcc 14.2.0, digest-checked), RadioFoundry pin fetched (unchanged) | done | [BASELINE_AUDIT.md](BASELINE_AUDIT.md) |
| A | Baseline audit: profiles, overlays, RTOS, tasks, memory ownership, A/B/C/D classification | done (BUILD, STATIC) | [BASELINE_AUDIT.md](BASELINE_AUDIT.md), [data/baseline_matrix.json](data/baseline_matrix.json) |
| B | Stack safety: ui 416 → 640 B, dmrrf 76 → 396 B (integration); method limits; infeasible edge | done (STATIC) | [STACK_ANALYSIS.md](STACK_ANALYSIS.md), overlay 0600 |
| C | Runtime stack section `m17_stack` (read only, schema 1, validity, counters), host test, cost measured | done (BUILD, HOST); **NOT HARDWARE VERIFIED** | [RUNTIME_DIAGNOSTICS.md](RUNTIME_DIAGNOSTICS.md), overlay 0601 |
| D | Memory: −600 B RAM saved, 8 KiB / 32 KiB reserve met in every daily and lean profile | done (BUILD) | [MEMORY_ANALYSIS.md](MEMORY_ANALYSIS.md), [MEMORY_COMPARISON.md](MEMORY_COMPARISON.md) |
| D2 | Feature preservation matrix (machine-readable) | done (STATIC) | [FEATURE_MATRIX.md](FEATURE_MATRIX.md), [data/feature_matrix.json](data/feature_matrix.json) |
| E | UI regression in the simulator (102 runs), layout check, menu audit, gallery | done (SIMULATION) | [UI_REGRESSION.md](UI_REGRESSION.md) |
| F | All 20 profiles built; 5 profiles built twice in two clean checkouts | done (BUILD) | [BUILD_MATRIX.md](BUILD_MATRIX.md), [REPRODUCIBILITY.md](REPRODUCIBILITY.md) |
| G | Windows toolkit `tools/firmware-validation/` + Hebrew guide | done (HOST) | [WINDOWS_VALIDATION_GUIDE_HE.md](WINDOWS_VALIDATION_GUIDE_HE.md) |
| H | External flash audit (read only) and Phase 18 requirements | done (STATIC) | [EXTERNAL_FLASH_AUDIT.md](EXTERNAL_FLASH_AUDIT.md) |
| T | Tests run and recorded, skips with reasons | done | [TEST_RESULTS.md](TEST_RESULTS.md) |
| R | Reports (EN + HE), hand-off, PR to `develop` | done | [HANDOFF.md](HANDOFF.md), [REPORT_HE.md](REPORT_HE.md) |
| HW | Supervised hardware validation | **not started (owner)** | [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md) |
