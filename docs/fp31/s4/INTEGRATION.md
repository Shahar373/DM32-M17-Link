<!-- SPDX-License-Identifier: MIT -->
# S4 integration: optional features and the review findings

2026-12-24. **HOST / SIMULATION.** No radio, no RF, no Pi, no real Telegram. No feature branch is merged here; the other
sessions' files were applied to temporary checkouts only.

## Findings of [UPDATER_REVIEW](../UPDATER_REVIEW.md#s4)

| # | Commit | What changed | Evidence (`gateway/tests/integration/test_fp31_s4_review.py`) |
|---|---|---|---|
| S4-1 | `aa29b92` | `extra_lock_dirs` in the snapshot, `hold_port(extra_lock_dirs=)` all or nothing, `contracts.fp31 = 2` | another process holds every named directory; a Phase 10 style lock is refused; a Phase 10 holder blocks `resume`; `tests/sdk/test_lease_sidecar.py` |
| S4-2 | `f0a9cb1` | a radio start that raises closes again and restores the previous state (`resume_failed`); a failing `hddata.start` is logged and the hand-back completes | both failures injected, then resume works |
| S4-3 | `62e9061` | every transport is watched and `/proc/self/fd` is asked; unproven close → stays `releasing` with `problem`, the gateway keeps the lock, `close_failed` | close and stop failures injected; lock and Phase 10 lock refused; recovery by resume and by restart |
| S4-4 | `fb95023` | no behaviour change (C7) | resume with the cable pulled: `gateway`, radio not connected, TX disarmed; stale generation |

Process termination and gateway restart are also covered by S7's `test_fp31_s7_lease_process.py`, unchanged and passing.

## Registration

| Feature | How it is found | Head tested |
|---|---|---|
| S1 updater | router by `api/adapters.py` until it has `build(ctx)` (S1-8); page by `features/update-shell` | `68babbf` |
| S2 CPS | its own `build(ctx)` and `features/cps/index.tsx` | `4825ca4` |
| S6 laboratory, offline maps | `api/adapters.py`, `features/lab-shell`; own `lab.sqlite3`, no gateway migration; no new event type | `b127bc8` |

The pages are in the advanced view only.

## Matrix (`docs/fp31/s4/matrix.sh S1 S2 S6`)

The script builds the web application and runs the S4 tests with none, each, and all three.
Results of the last full run are in [HANDOFF](HANDOFF.md).

## Outstanding

**S1** (at `68babbf`): its lease client sends no `owner` and ignores `lock_dir` (S1-1 to S1-7): a managed update is refused by
this gateway, and nothing is opened. One test here is marked `xfail` for it. Its installer puts `m17link_updater` in its own
virtual environment, so the gateway's web page will say "not installed" until the package is also installed for the gateway.

**S2** (at `4825ca4`): its test `test_the_gateway_is_refused_as_merged` now fails, as its request 005 expects; S2 changes it
to expect success. Its other 19 lease tests pass with its stand-in switched off.

**S2 requests 002, 004, 005.** 005 items 1–3 are done. Open: item 4 (`default_run_dir` should prefer an existing
`/run/m17link`) and item 5 (one key for `\\.\COM5`, `com5`, `COM5`). Request 002: the gateway's body limit stays 2,500,000
bytes, so a larger CPS import gets 413. Lock files are mode 0640 of the gateway's user: on the Pi an updater or CPS must run
as `m17gw` (S1's unit does). Not tested on a Pi.

**S6:** `mode_requested` is recorded as unknown; `lab.sqlite3` is not in the gateway's backup.

**S7:** the updater needs an administrator token (no narrower role exists). `test_oldsdr_tool.py::test_install_switch_and_roll_back`
fails in this container, as at the baseline.
