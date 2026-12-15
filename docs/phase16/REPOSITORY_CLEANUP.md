# Repository cleanup plan (Phase 16A)

**Plan only.** Phase 16 deleted, rewrote or force-pushed nothing. Every step below needs the owner's approval and
is safe only after the condition in its row holds. The data comes from the
[branch audit](../development/repository/BRANCH_AUDIT.md).

## 1. Order of operations

1. Merge the Phase 16 PR (`integration/phase-16 → develop`) once its checks pass.
2. Make `main` the default branch on GitHub (Settings → Branches). Until then the default stays
   `claude/stoic-goldberg-go1z0c`.
3. Protect `main` and `develop` (section 3).
4. Close PRs #1 and #2 as superseded, with a comment that links the Phase 16 PR. Both target `codex/c1a-timing`,
   a Phase 8 branch whose content is already in `develop`.
5. Archive the historical branches as tags (section 2), then delete the branches. Never delete a branch before its
   tag exists and `git merge-base --is-ancestor <tip> origin/develop` succeeds. For the old line, the check is
   against the history merge `01bc838`.
6. After the PR merges, delete `integration/phase-16` and the session branch `claude/friendly-edison-wx0i1p`.

## 2. Branches

| Branch | Unique commits | Condition before deletion | Archive tag |
|---|---|---|---|
| `claude/stoic-goldberg-go1z0c` | 0 | default moved to `main` | `archive/phase0-7-default` |
| `claude/gifted-dirac-wcmwbj` | 0 | none | `archive/phase8-s3-radio-ui` |
| `claude/radio-ui-hebrew` | 0 (same commit as above) | none | (same tag) |
| `claude/gracious-curie-y7kgt7` | 0 | none | `archive/phase8-s2-linkq` |
| `claude/nice-ramanujan-2zu5nc` | 0 | PR #1 closed | `archive/phase8-s1-studio` |
| `codex/c1a-timing` | 0 | PRs #1 and #2 closed | `archive/phase8-c1a-timing` |
| `claude/eloquent-meitner-ukhjdw` | 0 | PR #2 closed, Phase 16 PR merged | `archive/phase12-session1` |
| `claude/dreamy-pasteur-3v0ec5` | 0 | Phase 16 PR merged | `archive/phase13a-station-map` |
| `claude/tender-lovelace-jo518r` | 0 | Phase 16 PR merged | `archive/phase14a-home-station` |
| `claude/trusting-dirac-jdzh3t` | 0 | Phase 16 PR merged | `archive/phase15a-memory` |
| `integration/phase-16` | – | Phase 16 PR merged | none needed |
| `claude/friendly-edison-wx0i1p` | – | Phase 16 PR merged | none needed |

Commands (the owner runs them, never a script without review):

```bash
git fetch origin
for b in claude/gifted-dirac-wcmwbj claude/gracious-curie-y7kgt7; do
  git merge-base --is-ancestor "origin/$b" origin/develop && echo "$b contained"
done
git tag archive/phase8-s3-radio-ui origin/claude/gifted-dirac-wcmwbj
git push origin archive/phase8-s3-radio-ui
git push origin --delete claude/gifted-dirac-wcmwbj      # only after the tag is on GitHub
```

## 3. Branch protection (single maintainer)

For `main` and `develop`:

- require a pull request before merging, with **0 required approvals** (one maintainer);
- require these status checks: `linux`, `gateway`, `apps (3.11)`, `apps (3.12)`, `memory-and-docs`, `firmware`;
- block force pushes; block deletion;
- do not require signed commits, and leave "include administrators" off, so the owner can still repair an
  emergency by hand.

Phase 16 tried to set this through the API. The result is recorded in [CI_REPORT.md](CI_REPORT.md) §4.

## 4. Files

| Item | Action |
|---|---|
| Superseded documents | Marked with a "Superseded" banner at the top that links to the current document. No document was deleted |
| `docs/development/CHATGPT_HANDOFF.md`, `CLAUDE_STATUS.md` | Historical; superseded by [HANDOFF.md](HANDOFF.md) and [STATUS.md](../../STATUS.md) |
| Build directories, captures, personal configuration, keys, tokens, databases | Covered by `.gitignore` (Phase 16J). Golden vectors and test fixtures stay tracked |
| Large files | None over 5 MB are tracked (checked with `git ls-files -s` plus `git cat-file -s`) |
