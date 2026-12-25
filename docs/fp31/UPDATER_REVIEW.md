<!-- SPDX-License-Identifier: MIT -->
# Updater and lease: findings between S1 and S4

2026-12-24, last checked on 2026-12-25 against S1 `80938598` and S4 `ed4997a2`. Owner: S7. S4 `8dfc8063` is merged ([log](ENABLING_REVIEW.md#log)). S1 `68babbfc` was read and its lease client was run against the merged
gateway over loopback HTTP; it is **not merged**. HOST / SIMULATION; no radio, no RF. The rules are C3 and C7 of
[SHARED_CONTRACTS](SHARED_CONTRACTS.md), revision 3.

**State:** S1 answered all ten findings at `f094b9b6`. Its head `80938598` changes nothing about S1-11 and S1-12. S4-1 to S4-4 are fixed on S4's branch and **not merged**. **The updater is not merged.**

| Finding | S7's own check |
|---|---|
| S1-1, S1-2, S1-3 | read; the managed hand-over passes with real processes against S4 `0c8fda0c`: held, returned, updater killed, gateway killed (SIGKILL) and restarted, gateway gone |
| S1-4, S1-6, S1-7 | read, and run by the scenarios below: right |
| S1-8 | the router is mounted and guarded (I-14) |
| S1-5, S1-9, S1-10 | read only, looks right |
| **S1-11, new, blocking** | **shown by a test**: with one named folder that cannot be locked the updater still wrote the firmware and ended `DONE`. `lease.py`, `acquire`: a folder that the gateway names is left out when `os.path.isdir` says no. That is also the answer when the updater's user may not look into it, such as `/var/lib/m17link-gateway/run`. Then Phase 10 is **not locked out during a write**, and nobody is told. C3 rule 3: a folder that cannot be locked counts as held |
| S1-12, new | contracts revision 3: `firmware_installed` and `gateway_next` in the job and in `update.gateway`. Today, when only the gateway did not come back, the screen gives no advice to flash again, which is right, but `success` is false and no line says that the installation succeeded |

**The 14 scenarios** are written ([test_updater_scenarios.py](../../tests/fp31_integration/test_updater_scenarios.py)) and use S4's real revision 2, no stand-in.
SIMULATION, CI run [51691675447](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51691675447): `92c007d9` with S4 `ed4997a2`, S2 `0afd59d5` and S1 `80938598`, merged in the runner only.

| Part | Result |
|---|---|
| I-1 to I-14 | **all passed, none skipped** |
| the test of S1-11, beside the 14 | **failed**, so the run is red, and rightly so |
| port ownership and the other tests of `tests/fp31_integration` | passed |
| S1's own suite, with the pinned flasher | 202 passed, 1 skipped (the test for an old gateway, which this one is not) |

An earlier run, [51687807803](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51687807803), also failed I-10 (missing capability) and I-14. Both were defects of S7's new tests, not of the updater, and are corrected.

**Limits:** the updater's radio, the gateway's radio and the answer to GET_INFO are three separate simulations. In these tests the gateway runs in a thread; the kill of a real gateway process is
in `test_ownership.py`. The scenarios are not in the ordinary CI until the updater is merged; then they must get the flasher there, because they fail without it.

## S1

The findings at `68babbfc`; the table above says what became of them.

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
