# Phase 27A baseline (SOURCE REVIEW, CI)

Recorded at the start of Phase 27A, from the GitHub REST API and a fresh fetch.

| Item | Value |
|---|---|
| `main` | `5be7a85ad255c931a574f869c4c20d38f4c8260e` (never touched by this phase) |
| `develop` | `31128507d61f6b2de0a76a77be0e1b3e716aef7c` (expected `3112850`: matches); every check run green |
| PR #16 `feature/preview-ui` (Phase 25B, Preview 1 UI) | head `141a2e6a9bd1f11520071477b2a3822ec7906594`, base `develop`, mergeable clean, 35 checks success + 1 skipped |
| PR #17 `feature/audio-selftest` (Phase 22C, Audio Test) | head `b97f7698e15b11032518e37fde9921d89ee6252f`, base `develop`, mergeable clean, 35 + 1 skipped |
| PR #18 `feature/device-diagnostics` (Phase 26A, diagnostics) | head `8871427d284df8720c4c3d31ccd037d1bb1949b2`, base `develop`, mergeable clean, all green |
| Merge base of the three | `3112850` |
| Comments / review comments on the PRs | 0 / 0 |
| File overlap between the three PRs | none |
| Branch protection API | 403 (not readable with this token); a repository ruleset requires 6 status checks and an up-to-date branch (learned at the first merge attempt of #17, see MERGE_LOG.md) |
| RadioFoundry pin (`firmware/upstream.lock`) | PR 1593 head `56417e3ea1660122d5911e94bd4f761efbc46b74` (unchanged) |
| Toolchain | csky-elf-gcc 14.2.0 (fetched, digest verified by `fetch_toolchain.sh`) |
| Linker regions | FLASH 901,120 B (APP_BASE 0x0300C000 to the codec slot 0x030E8000), RAM 211,456 B (0x10000 to the codec window 0x43A00) |
