# Phase 27A executive summary: M17Link Preview 1 RC1

**Decision: CONDITIONAL GO** for the owner's Phase 27B hardware evaluation of `m17link-preview` (RC1), under the
conditions below. This is not a release: no image is published, nothing was flashed, and no physical test was run.

## What was done

- PRs #16 (Preview 1 UI), #17 (Audio Test) and #18 (device diagnostics) reviewed, rehearsed locally, and merged into
  `develop` in order with normal merge commits, each after green CI and with green post-merge `develop` CI
  (MERGE_LOG.md). One Phase 27A integration PR carries the rest.
- RC1 profile: `m17link-preview` = Phase 25B Preview + Audio Test level 3 (8192 B pool) + diagnostics level 2, limiter
  unchanged (28000). No other profile changed (PREVIEW_CONFIGURATION.md).
- Audio Test and Device info are rows 8 and 9 of the M17 screen; the duplicate Audio Test row elsewhere is removed in
  Preview; rows exist only when linked (AUDIO_INTEGRATION.md, gallery/NAVIGATION_MAP.md).
- Stack: radio task 716 B static free (floor 704), reviewed down to the frame; new `m17link-preview` floors
  (= Lean's; no floor lowered) (STACK_REPORT.md).
- Build matrix of 11 configurations; RC1 flash 77.39 %, RAM 83.18 %, both reserves and planning targets met, 0
  warnings (BUILD_MATRIX.md, MEMORY_REPORT.md).
- Reproducible: two independent clean worktrees give the same SHA-256 (REPRODUCIBILITY.md).
- Stability: 160,000 seeded navigation actions under ASan + UBSan, 0 failures. 60-minute endurance (seed 60): run 1
  found a simulator defect (F-8: the host simulator's zone-edit stub; not firmware), fixed; run 3 under ASan + UBSan,
  1,212,000 actions, 0 failures (run 2 was a plain build, recorded as such). 38,975 Audio Test cycles, 50,000
  diagnostic snapshots (STABILITY_TESTS.md).
- Full host regression green (TEST_RESULTS.md); CI extended (CI_REPORT.md).
- Diagnostics collector: 5 defects fixed (PR_REVIEW.md); 6 synthetic example reports.
- Windows evaluation package generator (no image in git, no flashing tool), Hebrew documents, gallery (48 frames,
  EN/HE, dark/light, PDF, selector), Phase 27B plan (56 tests, A–M) with printable Hebrew checklist and offline form.

## Severity summary (KNOWN_ISSUES.md)

Blocker: none. High (process): no hardware test (KI-1); recovery route R1 never run on this radio (KI-2).
Medium: installed firmware unknown (KI-3); c2fx 3200 licence open (KI-4). Low: 5. Info: 4.

## Conditions of the GO (all are the owner's, before any install)

1. Read and record the installed firmware (read-only) and the radio identity (A1–A2).
2. Re-verify both backups and the stock file by SHA-256, and keep an offline copy (B1–B3, C1).
3. Read the recovery document and accept that R1 has never been run on this radio (C2–C3).
4. Build the image privately and match its SHA-256 to the recorded one (D1).
5. Run Phase 27B in order and stop at any STOP condition.

## Why not GO, why not NO-GO

Not GO: nothing is HARDWARE_VERIFIED and two process risks are open. Not NO-GO: every software gate passes (build,
budgets, stack gate, reproducibility, regression, campaigns), no safety rule was relaxed, and the open items are
owner checks that the package guides step by step.
