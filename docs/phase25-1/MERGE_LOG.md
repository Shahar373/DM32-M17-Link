# Phase 25.1: merge log

**Labels:** CI (GitHub Actions workflow `ci`, run IDs below). Every merge used a merge commit
(`PUT /pulls/{n}/merge` with `merge_method=merge` and the expected head SHA). No force-push, no rebase, no squash,
no branch deleted, no protection setting changed, `main` untouched (`5be7a85` before and after).

## Procedure for each PR

1. Read the PR's head SHA and base, and the current `develop` SHA.
2. If the PR's base was behind `develop`: update the PR branch with `develop` by a normal merge
   (`PUT /pulls/{n}/update-branch` with the expected head SHA), which creates a new head.
3. Wait for the `ci` workflow on that exact head (push and pull_request events) to finish with every job green.
4. Merge with a merge commit, naming the expected head SHA (the merge is refused if the head moved).
5. Wait for the `ci` workflow on the new `develop` commit; investigate any failure before the next merge.

Before the first merge, the full merge order had been rehearsed locally (develop + #14 + #13 + #12 + #11, all
overlays on a pristine pinned tree, five profiles built, every test suite run): see [BASELINE.md](BASELINE.md),
[OVERLAY_AUDIT.md](OVERLAY_AUDIT.md), [TEST_RESULTS.md](TEST_RESULTS.md). The merged tree after #11 is identical to
the rehearsal's merged tree (git tree `384ee057`).

## Merges

| Order | PR | Branch | Head merged | Update with develop | CI on head (run) | Merge commit | Merged (UTC) | CI on develop after (run) |
|---|---|---|---|---|---|---|---|---|
| 1 | #14 Phase 18B storage | `feature/storage-integration` | `b1b31f3` | not needed (base = develop `9aab6e6`) | green (49759120809 push, 49759130924 PR) | `250de69` | 2026-12-16 12:13:50 | green (49793970975) |
| 2 | #13 Phase 19B Messenger V2 | `feature/messenger-v2` | `80a756a` | `ed894b8` + develop `250de69` → `80a756a` | green (49794172396 push, 49794184325 PR) | `c10b0d6` | 2026-12-16 12:28:40 | green (49796675863) |
| 3 | #12 Phase 22B audio diagnostics | `feature/audio-loopback` | `72867ac` | `2ce7f65` + develop `c10b0d6` → `72867ac` | green (49796702208 push, 49796711431 PR) | `48d1dba` | 2026-12-16 12:44:26 | green (49799563889) |
| 4 | #11 Phase 25A Home E.3 | `claude/fervent-newton-brdrgn` | `ae6d57d` | `6bc8d07` + develop `48d1dba` → `ae6d57d` | green (49799585435 push, 49799596762 PR) | `b043a82` | 2026-12-16 13:03:09 | green (49803017088) |
| 5 | #15 Phase 25.1 integration | `claude/vigilant-brown-lnduzv` | the PR's last commit | based on develop `b043a82` | recorded in the final session report | – | – | – |

All update merges were clean (no conflict). The only file changed by two PRs, `firmware/rf_tree/core/m17link/m17link_ui.c`
(#13 and #11), merged automatically: the hunks are disjoint ([OVERLAY_AUDIT.md](OVERLAY_AUDIT.md)).

The `release` job of the workflow is skipped on pull requests and assembles a package on the runner only on push; it
publishes nothing (only a manifest, checksums and a preflight report leave the job), unchanged by this phase.

## Branches

No branch was deleted. The four PR branches remain on the remote. The Phase 25.1 work is on
`claude/vigilant-brown-lnduzv` (the session's assigned branch; the brief's preferred name `integration/phase-25-1`
was not created, to keep to one branch per session).
