# Phase 27A reproducibility (BUILD)

Method: `tools/phase27a/repro_check.sh <commit> D <empty scratch dir>` creates two independent clean `git worktree`
checkouts of the same commit, prepares the pinned RadioFoundry tree (56417e3e, `firmware/upstream.lock` unchanged) in
each, builds configuration D (`m17link-preview`) in each with the same toolchain, and compares the image SHA-256,
sizes, stack gate and warnings. Both worktrees are removed afterwards. The image's build identity uses the commit time
of the commit (`RFOUNDRY_GIT_TIME`), so every commit has its own SHA-256: a SHA is meaningful only with its commit.

Toolchain: `csky-elf-gcc (GCC) 14.2.0` (firmware/_work/toolchain). Make variables: see
`data/repro_rehearsal_fae4895.json` (`make_vars`), identical in both runs.

## Rehearsal on the integration branch (before the merges)

| Commit | Run 1 SHA-256 | Run 2 SHA-256 | Flash | RAM | Gate | Warnings | Result |
|---|---|---|---|---|---|---|---|
| fae4895 | e9368b6f…ba5b3 | e9368b6f…ba5b3 | 697,356 | 175,888 | PASS | 0 | **identical** |

Full record: `data/repro_rehearsal_fae4895.json`.

## Final run from the `develop` merge commit

Run after this PR merges, from the resulting `develop` merge commit, with the same script. Its result (commit,
SHA-256, sizes) is given in the Phase 27A final report to the owner; this file cannot carry it, because it is part of
the commit being measured. To repeat it:

```bash
M17LINK_FW_WORK=$PWD/firmware/_work tools/phase27a/repro_check.sh <develop merge commit> D <empty scratch dir>
```

The package's `BUILD_MANIFEST.json` records the commit (`matrix_source_commit`) and SHA-256 that a private build must
match (package/README_FIRST_HE.md, step D1).
