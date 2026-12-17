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

## Final RC1 build: `develop` merge commit `1579c0e` (the RC1 source, frozen)

The RC1 firmware source is the merge commit of PR #19, `1579c0ed48ab4221fc4fdb1cbefa7881b8dca104` (commit time
2026-12-16T21:58:41Z, `RFOUNDRY_GIT_TIME=1797458321`). No firmware change was made after it.

| Build | How | Image SHA-256 | Bytes | Gate | Warnings |
|---|---|---|---|---|---|
| 1 | `repro_check.sh 1579c0e D`, worktree 1 | `9cccd8fc258a3dd593c1e77bd26a05cb69f8f826c83e46997418b38b6339cd6e` | 697,356 | PASS | 0 |
| 2 | `repro_check.sh 1579c0e D`, worktree 2 | `9cccd8fc258a3dd593c1e77bd26a05cb69f8f826c83e46997418b38b6339cd6e` | 697,356 | PASS | 0 |
| 3 | `tools/phase27a/rc1_kit/build_rc1.sh`: fresh clone from GitHub, fresh RadioFoundry fetch, freshly downloaded toolchain, other directory | `9cccd8fc258a3dd593c1e77bd26a05cb69f8f826c83e46997418b38b6339cd6e` | 697,356 | PASS | 0 |

- **Final-build evidence manifest**: `data/final_build_1579c0ed48ab.json`, written by
  `tools/phase27a/final_build_evidence.py` from builds 1 and 2's own records (source commit, commit time, RadioFoundry
  pins, toolchain and its layer SHA-256, build identity and every make variable, image name, bytes and SHA-256, linked
  sizes, features, static stack per task, stack gate, warnings). Nothing in it was typed in.
- **Build 3's record**: `data/final_build_1579c0ed48ab_kit_check.json` (`"result": "MATCH"`): fourteen checks against
  the evidence, all PASS. With a tampered evidence hash the kit stops with FAIL and exports nothing (tested).
- **Image file name** `M17Link-Preview-1-RC1-1579c0ed48ab.bin` (built as
  `firmware/_work/pr/build/m17link-m17link-preview/rfoundry_dm32.bin`).

## The rehearsal measurement (historical)

`data/rc1_matrix.json` was measured on `d510b66`, a commit of the local rehearsal branch that was never pushed (the
integration branch was rebuilt on `develop` by cherry-picking it). Its image SHA-256 (`d10c1c84…ca15`) belongs to
that commit only. It stays as recorded, as the build matrix's data; it is **not** the RC1 image's identity. The package
generator reads the final-build evidence, not this file (`tools/phase27a/make_package.py`).

## Repeat it

```bash
M17LINK_FW_WORK=$PWD/firmware/_work tools/phase27a/repro_check.sh 1579c0ed48ab4221fc4fdb1cbefa7881b8dca104 D <empty dir>
sh tools/phase27a/rc1_kit/build_rc1.sh --evidence docs/phase27a/data/final_build_1579c0ed48ab.json --work <dir>
```

On Windows (WSL 2): `tools/phase27a/rc1_kit/README_BUILD_RC1_HE.md`.
