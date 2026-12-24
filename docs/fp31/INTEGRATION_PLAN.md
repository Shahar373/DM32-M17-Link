<!-- SPDX-License-Identifier: MIT -->
# Integration plan

2026-12-24. Owner: S7.

## Starting the six branches

The **coordination commit** is the commit of `integration/field-preview-3.1` that holds revision 1 of this directory, with green
CI. The coordinator states its full SHA when authorizing the sessions (a commit cannot name itself). Each session, in its own
clone, with `<SHA>` and its branch name:

```bash
git fetch origin integration/field-preview-3.1
```

```bash
git switch -c <branch> <SHA>
```

```bash
git push -u origin <branch>
```

Not from `develop`, not from a later head unless the coordinator says so. Then: read [README.md](README.md),
[SHARED_CONTRACTS.md](SHARED_CONTRACTS.md), [OWNERSHIP.md](OWNERSHIP.md); fill the session-start template of
[PARALLEL_SESSIONS.md](../development/PARALLEL_SESSIONS.md).

## Order

| Wave | What |
|---|---|
| 0 | this package; then `st02` from `release/fp3-rc1-preparation` @ `1d71e79` (**done** in Phase 1) |
| 1 | enabling commits: S4 (split, lease API), S3 (bit assignments, CPS limits), S2 (codeplug revisions). In this order, each merged alone: [ENABLING_REVIEW](ENABLING_REVIEW.md) |
| 2 | S1, S2, S4, S6 features; S3 firmware; S5 research in parallel throughout |
| 3 | merge order: **S4 → S2 → S6 → S1 → S3 → S5** (S5 adds only its research directory). S1 needs the [S1/S4 host integration test](UPDATE_ARCHITECTURE.md#integration-test-before-the-updater-is-merged) |
| 4 | full regression on the merged head, two clean firmware builds, review, then hardware stages with the owner |

After each merge of an enabling commit the other sessions **merge** the integration branch into theirs. No rebase of pushed
branches, no force push.

## Gate for merging a session into integration

1. Ownership check returns 0, or each exception has the coordinator's written approval.
2. CI green on the branch head; no test removed, skipped or weakened without a stated reason.
3. Contract conformance: examples and `tests/fp31` pass; contract changes went through S7.
4. Hand-off written, with what was and was not verified, using the categories of [TEST_MATRIX.md](TEST_MATRIX.md).
5. For firmware: two reproducible builds, gates, size/stack comparison, older profiles byte-identical or the change explained;
   old host against new firmware and new host against `5ea1b0d` both tested in simulation.
6. For the gateway: upgrade from and rollback to the FP3 gateway rehearsed with a database.

A pull request is opened only when the owner asks. Nothing merges to `develop` or `main` in FP3.1 without the owner.

## Release management

FP3.1 ships to no one by itself. A firmware candidate needs: pinned commit and SHA-256, two equal builds, gates, review,
rollback evidence, and a **new** owner approval naming the hash and radio. The FP3 pins stay as they are; FP3.1 candidates get
their own file. No binary is published ([C-1](PRODUCT_DECISIONS.md#conflicts-and-open-questions)).

## Cross-session dependencies

| Needs | From | Item |
|---|---|---|
| S1, S2 | S4 | lease release/resume (C3) |
| S1, S2, S6 | S4 | shell split, router mounting |
| S1 | S3 | artifact manifest inputs, capability expectations; later unit ID |
| S1 | S2 | codeplug export for the pre-update backup |
| S2 | S3 | limits table; any radio write path is **new firmware or protocol work** and ST-02-gated |
| S4 | S3 | automatic role on the radio; PTT priority behaviour |
| S6 | S4 | events, storage migration for experiments |
| S6 | S3 | any new on-radio counter |
| S5 | none | isolated |
