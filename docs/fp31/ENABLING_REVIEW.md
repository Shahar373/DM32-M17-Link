<!-- SPDX-License-Identifier: MIT -->
# Review of the enabling commits

2026-12-24. Owner: S7. Order fixed by the coordinator: **S4, then S3, then S2**. One at a time; the next starts when the one before is on
the integration branch with green CI. A review starts when the coordinator gives the **exact SHA**. A branch head that S7 happens to see is not a request.

## The same steps for each

1. The SHA is on the session's branch and descends from `d3c3c17`. If more commits lie before it than the enabling work, the session splits them first.
2. `python tools/fp31/check_ownership.py --session S<N> --base <merge base>` returns 0.
3. Read the whole diff. Contracts keep the current revision, or S7 raises the revision first.
4. CI is green **on that SHA**; name the workflows that did not start because of their paths, and start them. Compare the skip counts with [CI_COVERAGE.md](CI_COVERAGE.md).
5. `git merge --no-ff <SHA>` into the integration branch, alone. Run the suites below on the merged tree, push, wait for CI.
6. Record SHA, result and what was not verified in [the log](#log). The other sessions merge the integration branch into theirs.

Refused or sent back: a removed or weakened test or safety check, a changed meaning of an existing field, a new skip without a reason, unfinished feature work in the same commits.
A merge that breaks CI is reverted with `git revert -m 1`, never by a force push.

## 1. S4: API separation, Web extension points, port ownership, lease

| Must show | How |
|---|---|
| The split of `vgw/api/__init__.py` and the web shell changes no behaviour | the list of routes with role and CSRF is the same before and after, except for the new ones; `gateway/tests` unchanged and green |
| S1, S2 and S6 can add a router and a page **without editing S4's files** | a test registers a made-up router and page |
| `fp31.lease` v1 as in C3: the lock is the truth, the sidecar information; never stolen; no timeout | test with two processes; stale sidecar; owner killed |
| Hand-over order: no new TX → stop → `confirmed` or `not_connected` → TX_DISARM → close → unlock | test on the order of what is written; `unconfirmed` **refuses** |
| After `resume`: TX_DISARM and GET_INFO first; nothing queued before is sent; TX is not armed | test with a queued message |
| Admin role, CSRF and an audit event on release and resume (C15) | test per rule |
| `Origin` is checked on `/api/v1/ws` (X-15) | test with a foreign and a missing `Origin` |
| Database stays at schema 7, or the migration has a stated rollback | test with an FP3 database |

Suites: `gateway/tests`, `tests/{gateway,sdk,datavoice,hddata,system,system_integration}`, front-end typecheck, build and browser tests.

## 2. S3: capability assignments, host compatibility, configuration limits

| Must show | How |
|---|---|
| Only bits 20–23 and operations `0x0B`–`0x0F` are assigned; bit 7 stays unused; a bit is set only by firmware that does it | `tests/fp31`, and a build that has the bit |
| Old host with new firmware, and new host with `5ea1b0d` | simulation both ways |
| One table of limits (channels, zones, contacts, names, lists) with its source in the pinned tree | a test that reads the tree, required in `messenger-ui` |
| Existing profiles are byte-identical, or the difference is explained; `m17link-fp3-full` does not grow | image hashes at one commit time; [resource report](RESOURCE_BUDGET.md#regression-report) |
| Stack floors and `firmware/upstream.lock` untouched | diff |

Suites: `ctest`, `tests/{fp3,fp3_kit,firmware_validation,device_diagnostics,sdk}`, `gateway/tests`, UI simulator, `firmware` job.

## 3. S2: codeplug revision, shared channel model

| Must show | How |
|---|---|
| Existing `m17link-cps` v2 files, and v1, still read, and write back without loss | old files as fixtures |
| Revision digest does not depend on key order, platform or time | test on Linux and Windows |
| Limits come from S3's table, not from a second copy | after step 2 S2 merges the integration branch; its own constants go |
| Validation says error or warning, with codes in English and text in Hebrew | test of every code |
| No path writes to a radio (ST-02 is not done) | reading; no new serial use |
| An installed SDK contains the new package | wheel test; `pyproject.toml` is S4's, asked for in S2's request 001 |

Suites: `tests/{sdk,integration,system}`, `gateway/tests`, `tests/fp31_studio`. That last folder is new: **S7 adds it to CI in the merge**, or it would run nowhere.

## Log

| # | Session | SHA | Result |
|---|---|---|---|
| 1 | S4 | `8dfc8063` | **merged** alone as `29f77959`; [review](#review-of-s4-8dfc8063) |
| 2 | S3 | `6ddb12e0` | **merged** alone as `a3e9b352`; S7's part `f675b8de`; [review](#review-of-s3-6ddb12e0) |
| 2a | S4 | `c9f316e5` | **taken** alone as `c86ad617`: only `pyproject.toml`, so that an installed SDK contains `m17link.domain` |
| 3 | S2 | `87011072` | **merged** alone as `4c255c83`; [review](#review-of-s2-87011072) |

### Review of S4 `8dfc8063`

One commit on `d3c3c17`; 25 files, all S4's. The six later commits on its branch are not part of it. HOST / SIMULATION.

| Gate | Result |
|---|---|
| Behaviour kept | 98 routes before, 103 after: the lease (4) and `/api/v1/features`. No existing route changed its role. No existing test was edited |
| Extension without editing S4's files | made-up modules are mounted; a module without a role, with a raw WebSocket, or on a taken path is refused and named |
| Lease C3 | S4's tests hold the lock inside the gateway's process, so S7 added [a test with a second process](../../gateway/tests/integration/test_fp31_s7_lease_process.py): killed holder, stale sidecar, gateway restart: pass |
| Order, `unconfirmed` refuses, held queue, TX not armed | pass. After `resume`, GET_INFO and GET_STATUS come **before** TX_DISARM. They only read; C3 revision 2 says so |
| Role, CSRF, audit | pass |
| `Origin` on `/api/v1/ws` | foreign: refused. Missing: login still needed |
| Database | stays at schema 7; the lease is one key in the existing table |
| CI on `8dfc8063` | one failure, `sdr-modem`: `test_a_lost_final_report_is_asked_for`, the [known test defect](CI_COVERAGE.md) that the integration branch had already fixed |
| Suites on the merged tree, local | `gateway/tests` 1014 passed, 12 skipped; `sdk` 556; `datavoice` 161, 2 skipped; `gateway` 105; `fp31` 36; front end typechecks and builds. The rest in CI |

Four [open findings for S4](UPDATER_REVIEW.md#s4). They fail safe and block the updater, not this merge.

### Review of S3 `6ddb12e0`

One commit; 9 files, all S3's. HOST / SIMULATION. No firmware file, patch, profile or pin is touched, so no image changes and no build comparison is needed.

| Gate | Result |
|---|---|
| Bits and operations | 20, 21, 22 and `0x0B`–`0x0F`; 7 and 23 stay free; no number is used twice. The old test of S7 saw only bits written one by one and **would have passed wrongly**: rewritten |
| Old host with new radio, new host with an FP3 radio | both pass: the bits do not disturb GET_INFO, and an FP3 radio answers "unknown operation" to all five |
| Limits with their source | the test reads the pinned tree. It skipped without one, so it now runs in `messenger-ui`, where a skip fails. **First result there: with the next CI run** |
| Identity | names the data flash chip. Stable on radio B's Winbond: **not verified**. It never permits a write by itself (C1) |

### Review of S2 `87011072`

One commit on S4's enabling commit; nothing of S2's later work. HOST.

| Gate | Result |
|---|---|
| Old v1 and v2 files | read and written without loss (fixtures) |
| Digest on Linux and Windows | same fixtures; the Windows run is new in `windows-apps`. **First result with the next CI run** |
| Limits from S3's table | read only from S2's later work on (F2) |
| Codes and Hebrew text | every code has one |
| No path writes to a radio | true: no serial port is opened, `write_to_radio` still raises |
| Installed SDK | the wheel contains `m17link/domain` (after 2a); a test keeps it so |

Findings F1 to F5 are in [request 002](s7/requests/002-phase-2.md). None can reach a radio, so none blocks this merge.

### Suites on the merged tree

Local, on `4c255c83` with S7's additions: `gateway/tests` 1017 passed, 12 skipped; `sdk` 556; `integration` 171; `tools` 173, 1 skipped; `gateway` 105; `system` 50;
`firmware_validation` 33, 1 skipped; `device_diagnostics` 83; `fp3_kit` 75, **93 skipped**; `fp31` 64; `fp31_firmware` 19, 1 skipped; `fp31_studio` 29; `fp31_integration` 21; C tests 38 of 38.
**Not run locally:** `tests/fp3` (all 3 modules skip) and the skipped kit tests need RadioFoundry; only CI has it. Their result for this tree comes with the next CI run.
