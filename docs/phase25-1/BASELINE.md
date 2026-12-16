# Phase 25.1: baseline before integration

**Labels:** CI (remote state), BUILD (develop re-measured locally). Recorded 2026-12-16.

## Remote state at the start

| Item | Value |
|---|---|
| `main` | `5be7a85` (not modified by Phase 25.1) |
| `develop` | `9aab6e6` |
| PR #14 (18B storage) | head `b1b31f3`, base develop, merge base `9aab6e6`, clean, CI green, no reviews |
| PR #13 (19B messenger) | head `ed894b8`, same base, clean, CI green, no reviews |
| PR #12 (22B audio) | head `2ce7f65`, same base, clean, CI green, no reviews |
| PR #11 (25A Home E.3) | head `6bc8d07`, same base, clean, CI green, no reviews |
| Branch protection | not readable with the session's token (HTTP 403); treated as "required checks must pass" |

All four PRs were branched from the same develop commit and none had been rebased; the heads matched the
handoffs of the four sessions.

## Develop re-measured (BUILD)

Built with `tools/phase25_1/eval_matrix.py` against a pristine pinned RadioFoundry worktree prepared from the
develop sources (`9aab6e6`), toolchain csky-elf-gcc 14.2.0. Image limits: flash 901,120 B, RAM 211,456 B.

| Profile | Flash used | % | RAM used | % | UI stack free | Stack gate | Warnings |
|---|---:|---:|---:|---:|---:|---|---:|
| m17link-lean | 643,596 | 71.42 | 164,584 | 77.83 | 640 | PASS | 0 |
| m17link-lean-net | 671,156 | 74.48 | 172,648 | 81.65 | 640 | PASS | 0 |
| m17link-integration | 759,784 | 84.32 | 184,448 | 87.23 | 640 | PASS | 0 |
| m17link-daily | 684,104 | 75.92 | 183,640 | 86.85 | 640 | PASS | 0 |
| m17link-experimental | 780,708 | 86.64 | 185,168 | 87.57 | 628 | PASS | 0 |

These match STATUS.md (integration 759,784, experimental 780,708). On develop, `CONFIG_M17LINK_HOME=6` is
not known: the "B" row produced the plain lean image (643,596 B) without E.3, which is why `eval_matrix.py` now
fails a configuration that asks for E.3 but does not link it.

The JSON field `source_commit` of this run names the rehearsal commit the tool was run from; the firmware
sources came from the develop worktree (the tree is synced from that worktree, not from the tool's checkout).

## Tests on develop before integration

CI on `9aab6e6`: every job green (apps 3.11/3.12, apps-arm64, audio-lab, codec2-research, firmware, gateway,
linux, memory-and-docs, messenger-ui, sanitizers, storage, windows-apps, windows-labs, windows-mingw-cross,
windows-msvc, windows-validation).
