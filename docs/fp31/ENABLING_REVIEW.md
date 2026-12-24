<!-- SPDX-License-Identifier: MIT -->
# Review of the enabling commits

2026-12-24. Owner: S7. Order fixed by the coordinator: **S4, then S3, then S2**. One at a time; the next starts when the one before is on
the integration branch with green CI. A review starts when the coordinator gives the **exact SHA**. A branch head that S7 happens to see is not a request.

## The same steps for each

1. The SHA is on the session's branch and descends from `d3c3c17`. If more commits lie before it than the enabling work, the session splits them first.
2. `python tools/fp31/check_ownership.py --session S<N> --base <merge base>` returns 0.
3. Read the whole diff. Contracts keep `fp31-contracts 1`, or S7 raises the revision first.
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
| 1 | S4 | not supplied; branch still at `d3c3c17` | waiting |
| 2 | S3 | not supplied; branch still at `d3c3c17` | waiting for 1 |
| 3 | S2 | not supplied. `87011072` seen on the branch: ownership check only, **not reviewed** | waiting for 2 |
