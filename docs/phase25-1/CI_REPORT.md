# Phase 25.1: CI report

**Labels:** CI (GitHub Actions, workflow `ci` in `.github/workflows/ci.yml`; weekly `long.yml` unchanged).

## Changes (nothing removed, no threshold lowered, no test disabled)

| Job | Added in Phase 25.1 | Covers |
|---|---|---|
| `memory-and-docs` | `tools/repo/check_case_collisions.py` | Windows/macOS case-insensitive path collisions (casefold + NFC over every path prefix) |
| `memory-and-docs` | `tools/repo/make_project_dashboard.py --check` | the official project dashboard is current |
| `memory-and-docs` | `tools/phase25_1/make_reports.py --check` | the generated Phase 25.1 reports match their recorded data |
| `messenger-ui` | `pytest tests/home-e3` with `M17LINK_REQUIRE_SIM=1` | E.3 meter unit test, static checks, simulator states (a missing simulator fails) |
| `messenger-ui` | flow floor 83 → **133** | Phase 19B flows; the 19B store, adapter and m17a contract C tests already run through `make run` in `tests/messenger-ui` |
| `firmware` | `tools/phase25_1/eval_matrix.py --only D` + assertion that E.3 and V2 are linked | the combined Lean + E.3 + V2 build, held to the lean stack floors, UI ≥ 384 B, the 32 KiB / 8 KiB reserves and zero warnings; the five profiles' existing proofs and stack gate unchanged |
| `audio-lab` | `research/audio-lab/phase25-1/build_fuzz.sh` + `adiag_fuzz 1604 200` | the 22B diagnostic module under ASan/UBSan |
| `windows-labs` | `ANALYZE_BACKUP.bat` by its real name | the 18B launcher on a case-sensitive runner path |

Already covered before this phase and kept: the 18B store under ASan/UBSan and `tests/storage` (job `storage`),
overlay application on the pinned tree (`firmware`, `messenger-ui`: `build_profiles.sh --prepare` applies every
overlay; a rejected hunk fails the job), the five profiles' stack gate. The full endurance campaign stays out of the
per-push workflow (weekly `storage-endurance` in `long.yml`; the Phase 25.1 launcher for a local run).

`tests/tools/test_ci_policy.py` (5 checks on the workflow policy) passes with the new steps.

## Runs

| Commit | What | Run | Result |
|---|---|---|---|
| `9aab6e6` | develop before Phase 25.1 | 49672300550 | success |
| `b1b31f3` | PR #14 head | 49759120809 / 49759130924 | success |
| `250de69` | develop after #14 | 49793970975 | success |
| `80a756a` | PR #13 head after update | 49794172396 / 49794184325 | success |
| `c10b0d6` | develop after #13 | 49796675863 | success |
| `72867ac` | PR #12 head after update | 49796702208 / 49796711431 | success |
| `48d1dba` | develop after #12 | 49799563889 | success |
| `ae6d57d` | PR #11 head after update | 49799585435 / 49799596762 | success |
| `b043a82` | develop after #11 | 49803017088 | success |

The integration PR is #15 (`claude/vigilant-brown-lnduzv` → `develop`). Its own CI run and the `develop` run after
its merge finish after this file is committed, so they are recorded in the session's final report, not here.

## Runner incident on the integration PR

On the PR's head `581f47d` the `pull_request` run (49806740949) passed every job, including the new combined build
and report checks. In the `push` run (49806724474) the `linux` job failed in its first step, "System packages":
`apt-get update` received **403 Forbidden** from `packages.microsoft.com` on the GitHub runner, before any repository
code ran. The same job passed on the same commit in the other run. Re-running a job is not permitted for this session's
token, so this note is committed and the CI is judged on the next head; the failure is an infrastructure fault, not a
test result, and nothing was skipped or weakened.

