# Phase 25.1: reproducibility of the combined image

**Labels:** BUILD. Nothing was flashed. The image is not published.

## What was built

Configuration **D** (Lean + Home E.3 + Messenger V2), the combined configuration the brief asks about, at commit
`6a1d20e62b2ca3b6d86b00fa51b37d52f439b2e6` on `claude/vigilant-brown-lnduzv` (the integration code; later commits on
the branch change only documents and CI, but every commit has a different build identity, so hashes from another
commit differ by design).

Command (data in [data/repro.json](data/repro.json)):

```
M17LINK_FW_WORK=<work> tools/phase25_1/repro_check.sh 6a1d20e62b2ca3b6d86b00fa51b37d52f439b2e6 D <scratch>
```

For each of the two runs, independently:

1. a fresh `git worktree` of the commit (its own copy of every repository file);
2. a fresh `git worktree` of the pinned RadioFoundry commit `56417e3e` and a fresh `git submodule update --init`;
3. `firmware/scripts/build_profiles.sh --prepare` from that checkout into that tree (all 39 overlays);
4. `tools/phase25_1/eval_matrix.py --only D` (build, stack check, sizes, SHA-256).

Shared between the runs: the toolchain (csky-elf-gcc 14.2.0 from the pinned image) and the git object stores.
Build identity: `RFOUNDRY_GIT_TIME` from the commit time of `HEAD`, the same for both.

## Result

| Run | Image SHA-256 | Flash | RAM | .data | .bss | Build time |
|---|---|---:|---:|---:|---:|---:|
| 1 | `d372162e6c10e6d14a8b44759c22965773eed88896ffc22789da6a5816aea34d` | 669,864 | 165,320 | 1,032 | 110,188 | 40 s |
| 2 | `d372162e6c10e6d14a8b44759c22965773eed88896ffc22789da6a5816aea34d` | 669,864 | 165,320 | 1,032 | 110,188 | 41 s |

**Identical.** The full evaluation run ([BUILD_MATRIX.md](BUILD_MATRIX.md)), built in a third tree from a third
worktree of the same commit, produced the same SHA-256 for D. A rehearsal of the same check on the local rehearsal
commit `37f147b` was also identical (`36a5bd82…`, different commit, so a different identity).

Build times are wall-clock on a shared VM with `make -j` and include `--prepare`, the build and the stack check.

## Scope

This shows that the build is deterministic for one configuration on one host with the pinned toolchain. CI's weekly
`firmware-reproducibility` job (`.github/workflows/long.yml`) builds lean, lean-net and integration twice and compares
them on GitHub's runners; it was not changed in this phase.
