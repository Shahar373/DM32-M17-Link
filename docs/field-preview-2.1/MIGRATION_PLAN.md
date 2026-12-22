<!-- SPDX-License-Identifier: MIT -->
# From the integration branch to `develop`, then to `main`

Nothing here has been done. Each step needs the operator's approval.

| Branch | Commit on 2026-12-22 | Relation to `integration/field-preview-2.1` |
|---|---|---|
| `develop` | `f79cfa1` | an ancestor: it has nothing that FP2.1 lacks, so the merge has no conflicts |
| `main` | `5be7a85` | an ancestor of `develop` (559 commits behind it, none of its own) |

## 1. Accept the integration branch (software)

- CI green on the pushed commit, or every red job explained.
- The operator reads [RELEASE_NOTES.md](RELEASE_NOTES.md) and [STATUS.md](../../STATUS.md).

## 2. Merge into `develop`

One pull request, merge commit (no squash: the source branches' commits stay findable). FP2.1 in `develop` is not permission to install it.

Open pull requests into `develop` on that day:

| Pull request | Suggestion |
|---|---|
| 42, 66, 67, 68 (RC2 boot, RC2.2, RC2.1, RC2.3 A) | FP2 was built on this work. Check that nothing is missing, then close as contained |
| 57 (settings prototype) | FP2.1 has its own record and migrates that prototype's versions 1 and 2; close after a check |
| 33 (coherent receiver research) | independent; keep or close on its own merits |

After the merge, archive the seven source branches with tags before anyone deletes them.

## 3. Hardware acceptance

[HARDWARE_COMMISSIONING.md](HARDWARE_COMMISSIONING.md), in order. Results go into its table with the commit, by pull request. Failures become issues; the radio stays on FP2.

## 4. `main`

Needs all of these:

| Requirement | Why |
|---|---|
| Stages 1 to 3 passed; stage 4 passed or the DM32 gateway marked as preview | `main` today is the hardware-checked baseline |
| A settings key assigned by RadioFoundry instead of `0x8D17`, and reading the old key once | development keys must not ship |
| The c2fx table licence settled, or the voice codec changed | [KNOWN_ISSUES](../field-preview-2/KNOWN_ISSUES.md) |
| A version, release notes, no codec or vendor firmware in any package | [RELEASE_CHECKLIST](../release/RELEASE_CHECKLIST.md) |

A shallow clone can show the branches as unrelated. Run `git fetch --unshallow` before judging or merging.

Then one pull request `develop` → `main` and a tag. No force-push. Before it, tag the present `main`, so that going back is a checkout.
