> **Superseded (Phase 16).** Phase 9 record. Current: [docs/phase16/MASTER_CHECKLIST.md](../phase16/MASTER_CHECKLIST.md).

<!-- SPDX-License-Identifier: MIT -->
# Phase 9 status: Alpha 0.3 integration candidate

**Branch:** `claude/eloquent-meitner-ukhjdw` (the assigned writable branch; the brief preferred
`integration/alpha-0.3`). **Pull request:** [#2](https://github.com/Shahar373/DM32-M17-Link/pull/2) (draft, base `codex/c1a-timing`, not merged).
**Candidate commit:** `b8aa29b3e1111f48e57539e3a8e9fde5a0066865` (firmware images and tests refer to it; later commits only record results).

**Not ready for installation.** Everything below is IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED or
SIMULATION_VERIFIED. Nothing is HARDWARE_VERIFIED or FIELD_VERIFIED: no radio was flashed and nothing was transmitted.

## Definition of done

| # | Item | State |
|---|---|---|
| 1 | One permanent integration branch | Done: `claude/eloquent-meitner-ukhjdw` |
| 2 | All three development branches represented | Done: `95d3310`, `c081445`, `aec3eab` are ancestors of the head ([BRANCH_INTEGRATION.md](BRANCH_INTEGRATION.md)) |
| 3 | Merge conflicts resolved | Done ([CONFLICT_RESOLUTION.md](CONFLICT_RESOLUTION.md)) |
| 4 | Firmware build matrix tested | Done: 7 profiles, 0 warnings, reproducible ([BUILD_MATRIX.md](BUILD_MATRIX.md)) |
| 5 | Studio works with the integrated SDK | Done offscreen: Studio tests pass, quick replies read and written over the SDK |
| 6 | Firmware and host status protocols agree | Done: fixtures from the integrated C; v1, v2, v3 ([API_COMPATIBILITY.md](API_COMPATIBILITY.md)) |
| 7 | Complete regression executed | Done ([REGRESSION_REPORT.md](REGRESSION_REPORT.md)) |
| 8 | Remaining failures documented | No failing test; open items in [KNOWN_ISSUES.md](KNOWN_ISSUES.md) |
| 9 | Hardware dependencies explicit | [HARDWARE_READINESS.md](HARDWARE_READINESS.md) |
| 10 | Validation package prepared | [WINDOWS_VALIDATION.md](WINDOWS_VALIDATION.md), review package below |
| 11 | Branch pushed | Done |
| 12 | Draft PR prepared, not merged | Done |

## By sub-phase

| Sub-phase | Result | Label |
|---|---|---|
| 9.1 Source integration | Three merges, six known issues closed, four semantic conflicts fixed | HOST_VERIFIED |
| 9.2 Build matrix | daily, integration (new), experimental, c1a, c1a-ramfft, msg-long, daily-rx-only; no simulator code in any image | BUILD_VERIFIED |
| 9.3 Transport | CR-001..007 verified on the host; S2-B fixed (status v3); S2-C reviewed and deferred | HOST_VERIFIED |
| 9.4 Messaging | Store 80/160 B, routes, no silent receipt loss, F_CUT/F_LONG marks, UTF-8 boundaries 1..161 B | HOST_VERIFIED, SIMULATION_VERIFIED |
| 9.5 Quick reply sync | QR_GET/QR_SET, capability bit 9, checked whole, read back, volatile | HOST_VERIFIED, SIMULATION_VERIFIED |
| 9.6 Radio UI | Integration profile settings; host TX state with "unavailable"; real backends for link quality, TX inhibit, stream and queue, cancel, message status, quick reply editing, size limits; no fixture data in images | SIMULATION_VERIFIED, BUILD_VERIFIED |
| 9.7 Link quality | Counters halve at 65535 frames with a SCALED flag; station eviction, source change, late entry, unattributed frames, duplicates, gaps, resync jumps, torn reads and 300,000-frame runs tested | HOST_VERIFIED |
| 9.8 Memory and stack | Every task fits; UI −8 B; Hebrew scratch buffers single-owner (UI task); 4 ranked candidates | BUILD_VERIFIED |
| 9.9 Codec 2 | Diagnostic tools and the `fef59f1` baseline unchanged; golden tests pass; timing BLOCKED on hardware | HOST_VERIFIED / BLOCKED |
| 9.10 Regression | CTest 11/11 (and ASan/UBSan), pytest 542/0/0, RadioFoundry host suite, uiSim, Codec 2 golden; campaign discrepancy explained | HOST_VERIFIED |
| 9.11 Visual review | [RADIO_UI_REVIEW.html](../development/ui-previews/phase9/RADIO_UI_REVIEW.html), [PDF](../development/ui-previews/phase9/review/RADIO_UI_REVIEW.pdf), 71 screenshots and the home comparison sheet as PNGs, with `manifest.json`, 16 Studio screenshots in `phase9/studio/` | SIMULATION_VERIFIED |
| 9.12 Windows and hardware readiness | Kit with parts A/B/C, offline check, firmware identification | IMPLEMENTED, HOST_VERIFIED (Linux) |

## Commits on the branch (Phase 9)

`8d7c583` (baseline, fast-forward) → `11abf2a` (Session 2) → `46a0c6f` (Session 3) → `b6a2fdb` (Session 1) →
`07bd7bf` → `cf80e4e` → `f6ea3d2` → `279cdc3` → `9c1acf8` → `03368ab` → `4e249b8` → `6347dc8` → `03aadfd` →
`2e8e7e7` → `4beb1a3` → `b8aa29b` (documents, **candidate**) → the recorded hashes and the Hebrew report.

Image hashes at the candidate: [BUILD_MATRIX.md](BUILD_MATRIX.md). Hebrew report:
[PHASE9_REPORT_HE.md](../release/PHASE9_REPORT_HE.md).

## Exact next operator action

Part A of [HARDWARE_READINESS.md](HARDWARE_READINESS.md): with Studio closed, run `windows\A_identify.bat COM4` from the
Windows kit and send back the `results` folder. It is read only: it does not flash, transmit or change any setting.
