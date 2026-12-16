# Hand-off: Phase 25.1 (integration, stabilisation, combined firmware evaluation)

- **Branch and last commit:** `claude/vigilant-brown-lnduzv` → `develop` through the Phase 25.1 integration PR (see
  [MERGE_LOG.md](MERGE_LOG.md)). PRs #14, #13, #12 and #11 merged into `develop` with merge commits `250de69`,
  `c10b0d6`, `48d1dba`, `b043a82`. `main` unchanged at `5be7a85`.
- **Done (with evidence label):**
  - Four PRs reviewed, rehearsed together on a pristine pinned tree, merged in order 18B → 19B → 22B → 25A after
    green CI on each exact head; develop CI checked after each (CI).
  - Fixes: E.3 typed frequency hidden during RX, "(status)" translated (SIMULATION); messenger adapter defects
    M1–M3 (HOST); one storage contract m17a@1.1 shared by the 18B store and the 19B adapter (HOST); `m17s_put`
    single scan and linear endurance verification (SIMULATION); launcher case and collision check (CI); audio
    diagnostic size asserts (BUILD).
  - Full 500k storage endurance campaign: PASS (SIMULATION, one seed).
  - Combined evaluation A–F and the five profiles: all within the 32 KiB / 8 KiB reserves, stack gate PASS, UI
    ≥ 384 B, no warnings (BUILD); configuration D (Lean + E.3 + V2) built twice from independent clean worktrees
    with identical SHA-256 (BUILD).
  - Combined gallery, 120 screens with simulator checks (SIMULATION); full regression (HOST, SIMULATION); CI
    additions (CI); documents, register, hardware matrix and plan, dashboards.
- **Not done / blocked (and why):**
  - Nothing ran on hardware: not authorised (HARDWARE NOT VERIFIED everywhere).
  - Storage on the radio: blocked by the missing owner-approved flash area (IR-18B-2 / S01).
  - Production limiter unchanged (instruction); audio diagnostics not linked (IR-22B-1); 1600 first-frame fix
    left to the codec owner (A07).
  - E.3 and V2 not made defaults in Lean (instruction; owner decision F12 after hardware group A).
  - Open defects: KI-25.1-1…12 ([KNOWN_ISSUES.md](KNOWN_ISSUES.md)).
- **Tests run and results (commands):** `tools/phase25_1/run_regression.sh <out> <tree>` (every suite PASS; skips
  itemised in [TEST_RESULTS.md](TEST_RESULTS.md)); `tools/phase25_1/eval_matrix.py --out …`;
  `tools/phase25_1/repro_check.sh <commit> D <dir>`; `tools/storage-analysis/run_endurance.py`;
  `tools/phase25_1/render_combined_gallery.py --tree …`.
- **Contracts changed (old version still supported?):** storage application contract m17a@1.0 → **m17a@1.1** (new
  reserved conversation ids, direct flag 0x04, META 4 floor). A 1.0 store with a station at id 1 or 2 would need a
  migration (S12); no 1.0 store exists outside simulation. No on-air format changed; message images backward
  compatible (Phase 19B `dst` byte in padding).
- **Integration requests for other owners:** [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) (register rows F10–F12,
  M07, S10–S12, A07).
- **Hot files touched:** `firmware/rf_tree/core/ui/m17l_home_e3.c`, `tools/messenger-simulator/storage_adapter/*`,
  `research/storage/integration/m17a.{h,c}`, `research/storage/lib/m17s.c`, `.github/workflows/ci.yml`,
  `docs/development/INTEGRATION_REQUESTS.md`, `STATUS.md`, `ROADMAP.md`, `docs/INDEX.md`,
  `docs/release/HARDWARE_VALIDATION_MATRIX.md`, `docs/development/data/project_status.json`.
- **Hardware checks needed before this can be called validated:** [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md)
  groups A (one radio) through F (storage, after an approved area).
- **Next step:** the owner chooses which hardware group to run first (A-1…A-8 need only the one DM-32UV and no
  transmission). Do not start the next phase from this hand-off without the owner.
