<!-- SPDX-License-Identifier: MIT -->
# Updater and lease: findings between S1 and S4

2026-12-25. Owner: S7. HOST / SIMULATION; no radio, no RF, no Pi. The rules are C3 and C7 of [SHARED_CONTRACTS](SHARED_CONTRACTS.md).

**State:** S4's locking package `d933e808` and the updater, S1 `c4346a12`, are **merged**. No blocking finding is open. The updater has never written a real radio, and nothing here approves that.

| Finding | S7's own check |
|---|---|
| S1-1 to S1-3 | the managed hand-over with real processes: held, returned, updater killed, gateway killed (SIGKILL) and restarted, gateway gone |
| S1-4, S1-6, S1-7, S1-8 | read, and run by the scenarios |
| S1-5, S1-9, S1-10 | read only |
| **S1-11** a lock folder that cannot be used was left out | **closed**: I-15 is a permanent gate with ten kinds of unusable folder. Refused before the port is opened, nothing written |
| **S1-12** revision 3 outcomes | **closed**: I-16 (recovery required) and I-17 (the five lines in four cases); a failed gateway recovery after a verified installation never advises to flash again |
| S1-13, found when S1 and S4 were joined | **closed**: a folder without permission was reported as "another program has the port" |
| S1-14, found by the review | **closed**: in direct mode a broken link to a known lock folder was skipped silently. S2 and S4 had the same (S2-11, S4-6), closed too |
| S4-1 to S4-4, S4-6, OW-1 | **closed**, read in full, and run with held, unreadable, absent and broken folders and with dead holders |

**The 17 scenarios** ([test_updater_scenarios.py](../../tests/fp31_integration/test_updater_scenarios.py)) use S4's real gateway, no stand-in, and run in `gateway-ci` with the pinned flasher; a skip fails the job.
On the merged tree: `tests/fp31_integration` 80 passed, none skipped; `tests/fp31_updater` 233 passed, 1 skipped (the test for an old gateway, which this one is not).

**Limits:** the updater's radio, the gateway's radio and the answer to GET_INFO are three separate simulations. In the scenarios the gateway runs in a thread; the kill of a real gateway process is
in `test_ownership.py`. Interrupting a real write stays deferred. The update page of the web application is built but has no menu entry yet: that comes with S4's web package.

## S1

The findings at `68babbfc`; all are settled, see the table above.

| # | Finding | Seen | Wanted |
|---|---|---|---|
| S1-1 | `release` is sent without `owner` | the gateway answers 422; every managed update ends in `handover_refused`, with a text about an unconfirmed stop | `owner: updater`; keep the gateway's own error code |
| S1-2 | The returned `lock_dir`, `port` and `key` are ignored; the lock goes to the updater's own default directory | with another directory the gateway still says `released`, and `resume` **was accepted while the updater held its lock**: two programs on one port | C3 rules 3 and 4; use `m17link.lease.hold_port` with the `generation` |
| S1-3 | An unreachable gateway falls back to the local lock (`lease.py`, `URLError`) | a running gateway at another address, and the updater's own lock directory: the updater went on as owner of a port the gateway had open | C3 rules 1 and 2. `test_a_stopped_gateway_leaves_the_lock_to_decide` states the old rule and is replaced by its opposite |
| S1-4 | No confirmed restart in time gives `DONE`, `post_check: not_checked` (`engine.py`, `_finish_write`), and the version is recorded as installed | by reading; `test_no_restart_confirmation_is_reported_as_not_checked` expects it | UNKNOWN, `boot_unconfirmed`; not recorded as a successful install; the gateway is not resumed |
| S1-5 | An operator's "yes" ends a `recover` job as DONE without GET_INFO | by reading | ask GET_INFO; `operator` is enough only for stock |
| S1-6 | `compare()` accepts a radio that reports no callsign | by reading | identity `unknown` |
| S1-7 | The answer to `resume` is ignored, and its failure is silent | by reading | the `gateway` fact and the `update.gateway` event |
| S1-8 | `routers/update.py` has `build_router(viewer, admin, log)` | S4's loader calls `build(ctx)`; the module would be reported as not mounted | `build(ctx)`, `NAME = "update"`; request 001 is then settled without an edit in S4's files |
| S1-9 | A job may start while the last one is `unconfirmed` (`Journal.unresolved` stops at `verified`) | by reading | refuse until `check` or `recover` |
| S1-10 | ACCEPTANCE U-8 pulls the cable during writing | by reading | mark **deferred**; simulation only |

Then: add the `check` job and `data.facts`, run `examples/update_outcomes.json`, and the changed start screen ([Confirmation](UPDATE_ARCHITECTURE.md#confirmation), not blocking).

Already right: the lock is taken before the port opens; the whole program flash is read back; no resume after a doubtful write; a killed job is never resumed; the journal is written before the step.

**Request 004:** the state order is accepted. `.gitignore`, `AGENTS.md`, `docs/INDEX.md` and CI entries are made by S7 in the merge. `updater/` is not put into a release
package before the owner decides on distribution (ID-1).

## S4

The findings of the enabling commit; all are settled, see the table above. **S4-5**, a syntax error on Python 3.11, was in S4's later work, which is not merged ([request 002](s7/requests/002-phase-2.md)); fixed there at `9a082514`.

| # | Finding | Seen | Wanted |
|---|---|---|---|
| S4-1 | The snapshot does not name `radio.extra_lock_dirs`, and `hold_port` takes one directory | during a lease another program could lock the Phase 10 directory: a Phase 10 gateway would open the port **during a write** | `extra_lock_dirs` in the snapshot, an additive argument of `hold_port`, `contracts.fp31 = 2` |
| S4-2 | An error after the radio was opened again (`hddata.start`) leaves the lease in `resuming` | every later `resume` says `lease_busy`; only a restart of the service helps | a state from which `resume` works |
| S4-3 | If closing the port fails, the state still becomes `released` | adapter connected, status `stopped` | not `released` while the port may be open |
| S4-4 | `resume` answers `gateway` while the radio is missing | radio `reconnecting` | no change needed; stated in C7, so that nobody takes it as proof |

S1's request 002 also asks for a local token. No new kind of login: an administrator token made with `m17link-vgw token create`, in a file only the updater's service can read, sent as Bearer to loopback only.
