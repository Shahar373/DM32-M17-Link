# Hand-off: Phase 27A (Preview 1 RC1)

- Branch and last commit: `integration/preview-1-rc1` (rebuilt on `develop` after the three PR merges); PR and merge
  commits: MERGE_LOG.md. PRs #16, #17, #18 merged into `develop` in that order.
- Done (with evidence label):
  - BUILD: RC1 profile, overlay 1500, 11-configuration matrix, `m17link-preview` stack floors, reproducibility (two
    clean worktrees, identical SHA-256).
  - SOURCE REVIEW: the three PRs, overlays, the radio task's deepest stack chain, recovery and compatibility.
  - HOST: full regression, device diagnostics (+3 tests), audio lab in full mode, Audio Test host checks, 10,000 +
    40,000 diagnostic snapshots.
  - SIMULATION: RC1 screens in uiSimRC1 (28 cases EN/HE, 6 make flows), 160,000-action campaigns and 60-minute
    endurance runs (run 1 found simulator defect F-8; run 3 under ASan + UBSan: 0 failures), gallery.
  - SYNTHETIC: six example diagnostics reports.
  - CI: new steps (CI_REPORT.md).
- Not done / blocked (and why): every physical test (not authorized in 27A: Phase 27B, owner only); reading the
  installed firmware (needs the radio); the c2fx licence answer (upstream).
- Tests run and results (commands): `tools/phase27a/run_regression.sh <out>` (TEST_RESULTS.md);
  `python tools/phase27a/stability.py …` (STABILITY_TESTS.md); `tools/phase27a/repro_check.sh <commit> D <dir>`;
  `python tools/phase27a/rc1_matrix.py --out …`; `python tools/phase27a/make_reports.py --check`.
- Contracts changed: none. Section 53 (`m17_diag_atest`, 22 keys, telemetry v1) is now linked in a profile; schema
  unchanged. The collector's grading is stricter (WARN for Audio Test failures and partial snapshots).
- Integration requests for other owners: menu_audit.sh does not cover the Preview (KI-6); the Hebrew alignment of the
  Audio Test run screen (KI-7); counters read outside the seqlock (KI-8).
- Hot files touched: `firmware/scripts/build_profiles.sh` (m17link-preview only), `firmware/stack_floors.json`
  (new m17link-preview entry only), `firmware/rf_tree/core/m17link/m17link_m17menu.c`, `.github/workflows/ci.yml`,
  `tools/device-diagnostics/*`, `tests/audio-lab/test_phase22c_atest.py`, STATUS.md, ROADMAP.md, docs/INDEX.md.
- Hardware checks needed before this can be called validated: HARDWARE_VALIDATION_PLAN.md (56 tests, A–M),
  in particular E2, E5, H4, J1, J5, K1, L3, M1, M2.
- Next step: the owner decides whether to start Phase 27B, after the pre-install checklist
  (package/PRE_INSTALL_CHECKLIST_HE.md). No further phase was started.
