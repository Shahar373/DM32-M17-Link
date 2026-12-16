# Phase 27A merge log (CI)

All merges through the GitHub REST API with `merge_method=merge` (normal merge commits) and the expected head SHA, so a
PR that changed after its review could not be merged by mistake. No force-push, no rebase, no branch deleted, `main`
untouched.

## Local rehearsal (before any remote merge)

On `integration/preview-1-rc1` from `develop` 3112850: `9974622` merge #16, `0c377a0` merge #17, `2f04de9` merge #18,
then the RC1 work. Overlays 0001–1500 applied to a pristine pinned tree; builds, tests and campaigns run (TEST_RESULTS.md).

## Remote merges

| Step | PR | Head merged | Merge commit on `develop` | Post-merge `develop` CI |
|---|---|---|---|---|
| 1 | #16 Preview 1 UI | `141a2e6a9bd1` (unchanged since baseline; 35 success + 1 skipped) | `95153b7566fc` | 18/18 success |
| 2 | #17 Audio Test | `aca33e50e4e7` = `b97f7698e15b` + a GitHub "update branch" merge of `develop` 95153b7 (the ruleset requires an up-to-date branch: the first merge attempt was refused "6 of 6 required status checks are expected"); 34 success + release skipped | `7ec1835f9652` | 18/18 success |
| 3 | #18 Device diagnostics | `ec91ca2683d5` = `8871427d284d` + update-branch merge of `develop` 7ec1835; 35 success + release skipped; no review comments | `c7fbd002a1e9` | in the PR description of step 4 |
| 4 | Phase 27A integration PR | branch `integration/preview-1-rc1`, built on `develop` `c7fbd002a1e9` by cherry-picking the RC1 commits of the rehearsal (the three rehearsal merges are not carried: their content is already on `develop`) | recorded in the PR and the final report | recorded in the final report |
