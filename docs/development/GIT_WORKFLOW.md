# Git workflow

Adopted in Phase 16 (2026-12-14). Summary in [CONTRIBUTING.md](../../CONTRIBUTING.md); cleanup of the older
branches in [docs/phase16/REPOSITORY_CLEANUP.md](../phase16/REPOSITORY_CLEANUP.md).

## Permanent branches

- **`main`**: the accepted baseline. Today it is `5be7a85`, the Phase 12.1 hardware-validated state. It moves only
  through a `release/*` or `hotfix/*` PR after the release checklist ([RELEASE_PROCESS.md](RELEASE_PROCESS.md)).
- **`develop`**: integrated development. Every change arrives by PR with green required checks.

## Temporary branches

| Prefix | From | Into | Deleted after merge |
|---|---|---|---|
| `feature/<topic>` | `develop` | `develop` | yes |
| `fix/<topic>` | `develop` | `develop` | yes |
| `refactor/<topic>` | `develop` | `develop` | yes |
| `docs/<topic>` | `develop` | `develop` | yes |
| `integration/<name>` | `develop` | `develop` | yes |
| `release/<version>` | `develop` | `main`, then back into `develop` | yes, after the tag |
| `hotfix/<topic>` | `main` | `main` and `develop` | yes |
| `claude/<name>` | `develop` | `develop` | yes (a Claude Code session's platform branch) |

## Rules

1. One concern per branch; rebase or merge `develop` into your branch while it is yours alone. Once a branch is
   shared or pushed for review, only merge (no rebase, no force-push).
2. PRs use [the template](../../.github/pull_request_template.md): evidence labelled HOST / SIMULATION /
   SYNTHETIC / HARDWARE, plus the safety checklist.
3. Merge with a merge commit for integration branches (history of each session stays visible) and squash for
   small single-topic branches.
4. Never delete a branch until `git merge-base --is-ancestor <tip> origin/develop` holds; archive historical work
   as `archive/<name>` tags first.
5. Never store generated firmware images in Git or publish them as releases. Never commit `firmware/_work/`.

## Two histories

The repository has two root commits (Phases 0–8 and the squashed import of Phases 0–10 onward). Phase 16 joined
them with a merge that keeps the newer tree (`01bc838`, strategy `ours`). Nothing was rewritten. `git log
--first-parent develop` follows the newer line.

## Protection (single maintainer)

`main` and `develop`: PR required, 0 approvals, required checks, no force-push, no deletion. Status:
[docs/phase16/CI_REPORT.md](../phase16/CI_REPORT.md).
