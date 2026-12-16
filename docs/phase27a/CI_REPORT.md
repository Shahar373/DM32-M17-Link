# Phase 27A CI report (CI)

## What Phase 27A added to `.github/workflows/ci.yml`

| Job | Added | Purpose |
|---|---|---|
| firmware | `m17link-preview` in the RX+TX build loop, the preflight, the stack check, the UI ≥ 384 B check and the stack gate | the Preview is built and gated like every M17Link profile |
| firmware | "Preview 1 RC1" step: `rc1_matrix.py --only D A`; asserts Audio Test 3 + diagnostics 2 linked, section 53 linked, pool 8192 B, gate PASS against the `m17link-preview` floors, both reserves, 0 warnings; and that A (Phase 25B) links neither module | combined overlays, feature guards, RC1 configuration |
| messenger-ui | `tests/preview` (M17LINK_REQUIRE_SIM=1) and `make run-m17l-rc1 run-m17l-atest run-m17l-devdiag run-m17l-devdiag-ui` | the RC1 simulator flows, EN/HE, dark/light |
| messenger-ui | short combined stability campaign (5,000 actions, seed 2027, ASan + UBSan simulator) | every push; the long campaigns stay separate (`tools/phase27a/stability.py`, by hand or long.yml) |
| memory-and-docs | device diagnostics pytest, the C module twice (alone and with the real Audio Test), dashboard and kit checks; `tools/phase27a/make_reports.py --check` (reports, diagnostics examples, validation plan) | tests/device_diagnostics, c/run.sh, report consistency |
| codec2-research | `tests/audio-selftest/run_all.sh` (after the pinned c2fx fetch) | Audio Test host checks, levels 1–3, ASan + UBSan |
| windows-labs | `START_DIAGNOSTICS_DEMO.bat` from a path with a space and Hebrew letters (report written), `COLLECT_DIAGNOSTICS.bat` with no port stops with exit 2 before any connection | Windows launcher validation |

No existing step, budget, floor or gate was removed or relaxed. The long campaigns (100,000 / 60,000 actions,
60-minute endurance) are not in the per-push CI; they are reproducible by seed.

## Results

| Run | Commit | Result |
|---|---|---|
| PR #16 head | `141a2e6` | 35 success, 1 skipped (release) |
| develop after #16 | `95153b7` | 18/18 success |
| PR #17 head (updated) | `aca33e5` | 34 success, 1 skipped |
| develop after #17 | `7ec1835` | 18/18 success |
| PR #18 head (updated) | `ec91ca2` | 35 success, 1 skipped (release) |
| develop after #18 | `c7fbd00` | in the integration PR |
| Phase 27A integration PR | its head | in the PR and the final report |
| develop after the integration PR | its merge commit | in the final report |
