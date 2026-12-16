<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: master checklist

| # | Brief item | Done | Evidence | Where |
|---|---|---|---|---|
| 5 | `m17link-preview` from Lean, HOME=6, V2, HE/EN, M17/analog/DMR/GPS/crash kept | yes | BUILD, HOST | PREVIEW_PROFILE |
| 5 | Other profiles' defaults unchanged | yes (experimental +20 B from shared fixes, documented) | BUILD, HOST | PREVIEW_PROFILE |
| 5 | Switches the integration session must enable, documented | yes | – | INTEGRATION_REQUESTS |
| 5 | Compared with Phase 25.1 D | yes | BUILD | MEMORY_REPORT |
| 6 | KI-25.1-1 fixed; current / last heard / historical / signal / missing / expired / unknown | yes | SIMULATION, HOST | HOME_E3_FINAL |
| 6 | No inferred distance, no invented value, no flicker | yes | SIMULATION | HOME_E3_FINAL, PERFORMANCE |
| 7 | Mode matrix, selected mode visible, no new air protocol | yes | source, SIMULATION | MODE_SELECTION |
| 8 | KI-25.1-4, KI-25.1-5, mixed direction, long names; explicit send; no storage change | yes | SIMULATION | MESSENGER_REVIEW |
| 9 | Tree before/after, key counts, access to every area, reserved rows, Back/Cancel | yes | SIMULATION | MENU_STRUCTURE |
| 10 | Boot concepts A, B, C; original default; owner art + converter; no RAM image, no delay, no private data; version; cost; build switch | yes | BUILD, SIMULATION | BOOT_SCREEN |
| 11 | Hebrew audit; no translation cost elsewhere | yes | SIMULATION | HEBREW_AUDIT |
| 12 | Regression tests for every listed area | yes, `tests/preview` (71) | HOST, SIMULATION | TEST_RESULTS |
| 12 | ≥ 10,000 actions, reproducible, sanitizers | 40,000, seeded, ASan + UBSan | SIMULATION | PERFORMANCE |
| 13 | Flash, RAM, BSS, data, stack, UI depth, allocation, redraw, start-up; 4 configurations | yes; start-up time on radio NOT VERIFIED | BUILD | MEMORY_REPORT |
| 13 | Gates: 82 % / 85 %, 32 KiB / 8 KiB, stack gate, UI ≥ 384, 0 warnings | all PASS | BUILD | MEMORY_REPORT |
| 13 | Two clean worktree builds, same SHA-256 | PASS | BUILD | data/repro.json |
| 14 | Screens EN/HE, dark/light, native/x3, before/after, HTML, PDF, selector, navigation map, concepts labelled | yes | SIMULATION | ui-previews/phase25b |
| 15 | 18 documents + dashboard | yes | – | docs/phase25b |
| 16 | Commits, push, PR to develop, CI | see HANDOFF | – | HANDOFF |

## Safety constraints

| Constraint | Kept |
|---|---|
| No flashing, no radio connection, no RF, no TX behavior change | yes: only builds and the host simulator |
| No regulatory, on-air protocol or flash-ownership change; no external flash writes; no encryption; no hopping | yes |
| No mandatory capability removed | yes (`test_preview_keeps_mandatory`) |
| `firmware/upstream.lock` unchanged | yes |
| Memory and stack thresholds not weakened; no test relaxed | yes |
| `main` and `develop` not modified; no merge; no branch deleted; no release | yes |
| Shared CI workflow, root STATUS.md, roadmap, central registers not modified | yes (proposals in INTEGRATION_REQUESTS) |
