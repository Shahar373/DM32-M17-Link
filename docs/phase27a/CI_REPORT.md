# Phase 27A CI report (CI)

## What Phase 27A added to `.github/workflows/ci.yml`

| Job | Added | Purpose |
|---|---|---|
| firmware | `m17link-preview` in the RX+TX build loop, the stack check, the UI ≥ 384 B check and the stack gate | the Preview is built and gated like every M17Link profile |
| firmware | offline preflight of `m17link-preview` next to `m17link-lean`'s (`tools/phase27a/check_preview_preflight.py`): every firmware/profile check must pass (TX guard proofs, real TX entry, host link, no RAM-stub entry, pinned revision); the one allowed FAIL is the full profiles' required-feature list, and only with exactly the network features Lean leaves out by design. The first PR run put the Preview in the full profiles' preflight loop and failed there (corrected; the preflight itself is unchanged) | Preview had no preflight before; none is relaxed |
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
| develop after #18 | `c7fbd00` | 18/18 success |
| Phase 27A integration PR | its head | in the PR and the final report |
| develop after the integration PR | its merge commit | in the final report |

## Failures seen on the integration PR, and what was done

| Run | Check | Cause | Action |
|---|---|---|---|
| PR #19 first head `08a4507` | firmware: Preview preflight | Phase 27A's own CI change put the Lean-based Preview in the full profiles' preflight loop; Lean leaves the network services out by design | corrected: `check_preview_preflight.py` (above); the preflight is unchanged |
| PR #19 first head `08a4507` | apps (3.12): `tests/system/test_phase16_e2e.py::test_s06_duplicate_reception_through_two_receivers` | not Phase 27A code (Station Map dedupe): the location has no ID or fix time, so the two receptions are duplicates only inside the 10 s window (`dedupe_window_s`), measured on wall-clock receive times; a slow runner can exceed it. Passes locally 5/5 and on `develop` | reported as a pre-existing timing-dependent test; not changed here (outside Phase 27A) |

