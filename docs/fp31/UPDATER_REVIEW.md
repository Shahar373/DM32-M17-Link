<!-- SPDX-License-Identifier: MIT -->
# Updater and lease: findings between S1 and S4

2026-12-24, last checked against S1 `68babbfc` and S4 `0c8fda0c`. Owner: S7. S4 `8dfc8063` is merged ([log](ENABLING_REVIEW.md#log)). S1 `68babbfc` was read and its lease client was run against the merged
gateway over loopback HTTP; it is **not merged**. HOST / SIMULATION; no radio, no RF. The rules are C3 and C7 of
[SHARED_CONTRACTS](SHARED_CONTRACTS.md), revision 3.

**State:** S1-1 to S1-10 are **all open**: S1's branch has not moved since the review. S4-1 to S4-4 are fixed on S4's branch and **not merged**. So the updater is not merged, and
the 14 scenarios are **not run: blocked, not passed**. Run again for this review: against S4 `0c8fda0c`, S1's managed hand-over ends with 422 (S1-1). A tree with
`updater/` fails [a test](../../tests/fp31_integration/test_updater_gate.py) until all 14 are there, and none may be skipped.

## S1

**Must be fixed before the merge**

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

The enabling commit passes. These remain on the integration branch; all of them **fail safe today** (TX stays blocked, the lock still decides), and all are needed before the updater is merged.
**Fixed on S4's branch:** S4-1 `aa29b92e`, S4-2 `f0a9cb11`, S4-3 `62e90616`; S4-4 has tests in `fb950234`. S7 read them, and checked S4-1 with real processes, Phase 10 and S2's client.
S4-2 and S4-3 were only read. New: **S4-5**, a syntax error on Python 3.11 in S4's later work ([request 002](s7/requests/002-phase-2.md)).

| # | Finding | Seen | Wanted |
|---|---|---|---|
| S4-1 | The snapshot does not name `radio.extra_lock_dirs`, and `hold_port` takes one directory | during a lease another program could lock the Phase 10 directory: a Phase 10 gateway would open the port **during a write** | `extra_lock_dirs` in the snapshot, an additive argument of `hold_port`, `contracts.fp31 = 2` |
| S4-2 | An error after the radio was opened again (`hddata.start`) leaves the lease in `resuming` | every later `resume` says `lease_busy`; only a restart of the service helps | a state from which `resume` works |
| S4-3 | If closing the port fails, the state still becomes `released` | adapter connected, status `stopped` | not `released` while the port may be open |
| S4-4 | `resume` answers `gateway` while the radio is missing | radio `reconnecting` | no change needed; stated in C7, so that nobody takes it as proof |

S1's request 002 also asks for a local token. No new kind of login: an administrator token made with `m17link-vgw token create`, in a file only the updater's service can read, sent as Bearer to loopback only.
