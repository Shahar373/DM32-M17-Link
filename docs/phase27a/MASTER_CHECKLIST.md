# Phase 27A master checklist

| § | Item | State | Where |
|---|---|---|---|
| 5 | Non-negotiable rules kept (no main, no direct develop push, no force-push, no history rewrite, no branch deleted, no CI/budget/gate weakened, no hidden failure, upstream.lock unchanged, no hardware/serial/flash/RF/microphone, no new persistent storage, no TX permission after restart, no automatic location or resend, no regulatory/protocol change, no encryption, no hopping, no unrelated feature, no public release) | ✔ | this phase |
| 6 | Baseline recorded; audit and local merge rehearsal #16 → #17 → #18; overlays 1200/1300/1400 | ✔ | BASELINE.md, OVERLAY_AUDIT.md, MERGE_LOG.md |
| 7 | `m17link-preview` = Lean + E.3 + V2 + M17 menu + boot A + EN/HE + themes + AT 3 + pool 8192 + diag 2, limiter 28000, `M17LINK_PREVIEW_EXTRA`, other profiles unchanged, Preview not promoted | ✔ | PREVIEW_CONFIGURATION.md |
| 8 | Audio Test and Diagnostics in the M17 menu; entry/exit/back/cancel/scroll/repeat/language/theme/long labels/module off; no dead rows; duplicate removed; navigation map | ✔ | AUDIO_INTEGRATION.md, gallery/NAVIGATION_MAP.md |
| 9 | Audio/diagnostics contract (22 keys, section 53, guards, no RF TX, resources) | ✔ | AUDIO_INTEGRATION.md |
| 10 | Stack review of the radio task; Preview floors; static ≠ runtime stated | ✔ | STACK_REPORT.md |
| 11 | Build matrix: 5 profiles + A–F; sizes, stack, warnings, SHA-256, budgets and reserves | ✔ | BUILD_MATRIX.md, MEMORY_REPORT.md |
| 12 | All regression suites, sanitizers | ✔ | TEST_RESULTS.md |
| 13 | ≥ 50,000 navigation actions, ≥ 1,000 audio cycles, ≥ 10,000 snapshots, 60-minute endurance; seeds; completed vs interrupted | ✔ | STABILITY_TESTS.md |
| 14 | Diagnostics tool review | ✔ (5 fixes) | DIAGNOSTICS_INTEGRATION.md |
| 15 | CI consolidation | ✔ | CI_REPORT.md |
| 16 | Remote merges in order, CI each time; one integration PR | see MERGE_LOG.md | MERGE_LOG.md |
| 17 | Reproducibility from the final develop merge commit | see REPRODUCIBILITY.md | REPRODUCIBILITY.md |
| 18 | Hardware compatibility and recovery review | ✔ | HARDWARE_COMPATIBILITY.md, RECOVERY_READINESS.md |
| 19 | Windows package (structure, Hebrew docs, manifest, sums, no image in git, no flashing launcher) | ✔ | PACKAGE_MANIFEST.md, package/ |
| 20 | Visual gallery: PNG, offline HTML, PDF, selector, navigation map, EN/HE, dark/light | ✔ | gallery/ |
| 21 | Phase 27B plan A–M, IDs, PASS/FAIL/NOT TESTED, stop conditions, Hebrew checklist, HTML form with JSON | ✔ | HARDWARE_VALIDATION_PLAN.md, package/ |
| 22 | docs/phase27a files, dashboard, STATUS/ROADMAP/INDEX | ✔ | this folder |
| 23 | Decision with severity classification | CONDITIONAL GO | EXECUTIVE_SUMMARY.md, KNOWN_ISSUES.md |
| 24 | Hebrew final report | ✔ | REPORT_HE.md |
