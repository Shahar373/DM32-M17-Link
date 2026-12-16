<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: master checklist

Labels: H = HOST, S = SIMULATION, Y = SYNTHETIC, C = C-SKY BUILD, HW = HARDWARE (none in this phase).

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 4 | Audit the Phase 22B module and re-measure | done | [EXECUTIVE_SUMMARY.md](EXECUTIVE_SUMMARY.md) (H, C) |
| 5 | Compile-time switch, disabled by default; menu with all rows; EN + HE; 240x320; keypad | done | overlay 1300, [gallery](../development/ui-previews/phase22c/GALLERY.html) (S) |
| 6 | Recording modes: original PCM vs A-law named, 3200, 1600; state, elapsed, available, memory, progress, errors; no silent degradation | done | [RECORDING_FORMATS.md](RECORDING_FORMATS.md) (H, S) |
| 7 | Microphone level: peak, RMS, clipping, saturation, duration, samples, units, no SPL, segmented meter, warning | done | gallery 02-05 (S) |
| 8 | Explicit state machine, safe on every exit | done | [AUDIO_STATE_MACHINE.md](AUDIO_STATE_MACHINE.md), fuzz (H) |
| 9 | Memory for disabled / meter / recording / full | done | [MEMORY_REPORT.md](MEMORY_REPORT.md) (C) |
| 10 | Codec 2 start-up click investigation | done | [STARTUP_CLICK.md](STARTUP_CLICK.md) (H, Y) |
| 10 | Limiter study, production unchanged | done | [LIMITER_STUDY.md](LIMITER_STUDY.md) (H, Y) |
| 11 | Versioned telemetry for Session 3 | done | `m17l_atest_tlm_t` v1, 64 B; 22 `atest.*` keys ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md)) |
| 12 | Host audio lab: offline reproduction, synthetic samples, Windows workflow, Hebrew script, results form | done | `audiolab atest`, `RUN_AUDIO_TEST_OFFLINE.bat`, [AUDIO_COMPARISON.html](../development/ui-previews/phase22c/AUDIO_COMPARISON.html), [RECORDING_SCRIPT_HE.md](RECORDING_SCRIPT_HE.md), [RESULTS_FORM.html](RESULTS_FORM.html) |
| 13 | ASan, UBSan, Valgrind, fuzz, C-SKY cross-build, static stack, 1000 cycles, memory stability; baseline with the feature off | done | [TEST_RESULTS.md](TEST_RESULTS.md) (H, C) |
| 14 | Gallery EN/HE, dark/light, all states, HTML, PDF, audio comparison page | done | 84 shots (S) |
| 15 | docs/phase22c set and an offline audio dashboard | done | this folder, [AUDIO_DASHBOARD.html](AUDIO_DASHBOARD.html) |
| 16 | Logical commits, branch pushed, PR to develop, CI watched, not merged | see [HANDOFF.md](HANDOFF.md) | |
| 3 | Safety boundaries | kept | no RF, flash, serial, device or network access; synthetic audio only |
| - | Validated on a radio | **no** | [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md) |
