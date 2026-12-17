# Hand-off: Phase 27A (Preview 1 RC1)

## Current validation status (2026-12-17)

- **Merged:** PR #21 (offline preflight kit) into `develop` as merge commit `2e0f68a`. All six required checks were
  green before the merge. The `release` job is skipped on pull requests by design: it assembles a release zip that is
  never uploaded, and it is not a required check. `main` is unchanged at `5be7a85`.
- **RC1 identity unchanged:**
  - Source `1579c0e`, image `M17Link-Preview-1-RC1-1579c0ed48ab.bin`, 697,356 B, SHA-256
    `9cccd8fc258a3dd593c1e77bd26a05cb69f8f826c83e46997418b38b6339cd6e`.
  - `git diff 1579c0e..develop -- firmware core` is empty.
  - The kit only reads the image.
- **Offline preflight kit:** [OFFLINE_PREFLIGHT_KIT.md](OFFLINE_PREFLIGHT_KIT.md). Delivered privately. Stage A
  (app-only) passed on the real RC1 image; the kit's own self-check also passed.
- **Real-device stage B: PENDING.** The kit's stage B (codec-merged image, real backups) and the program-flash
  read-back have not been run by the owner. No individual preflight check is marked passed for the radio.
- **On the radio (operator-reported, HARDWARE):** RC1 installed and booting. M17 packet TX and RX work.
  DM32 → RSP1B → Telegram and Telegram → Pluto → DM32 each delivered one message, with Hebrew preserved and shown
  correctly in the inbox. This is a bidirectional proof of concept, not a service.
  See [OPERATOR_HARDWARE_RESULTS.md](OPERATOR_HARDWARE_RESULTS.md). No logs, hashes or credentials are in the repo.
- **Bug KI-14:** a received M17 message is also stored and announced by RadioFoundry's shared inbox (the "DMR
  messages" screen), which drops Hebrew. Operator observation corrected 2026-12-17. Cause and the post-RC1 fix
  (`CONFIG_M17LINK_OWN_M17_INBOX`, not verified on hardware) are in
  [HEBREW_NOTIFICATION_BUG.md](HEBREW_NOTIFICATION_BUG.md). RC1 stays frozen.
- **Experimental gateway (operator lab, not in the repo):**
  [EXPERIMENTAL_RF_GATEWAY.md](../architecture/EXPERIMENTAL_RF_GATEWAY.md).
- **Next:** [NEXT_STEPS_ASSESSMENT.md](NEXT_STEPS_ASSESSMENT.md) (items A–I). No new phase is started; owner
  decisions first.

## Phase 27A hand-off (2026-12-16)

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
