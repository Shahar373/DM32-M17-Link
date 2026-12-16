<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: memory report

Evidence: **BUILD**. `tools/phase25b/preview_matrix.py` at commit 9d5e996, csky-elf-gcc 14.2.0, RadioFoundry PR 1593
(56417e3e). Data: [data/preview_matrix.json](data/preview_matrix.json). Nothing was flashed. Run time and stack use on
the radio are **NOT VERIFIED**.

Totals: flash 901,120 B, RAM 211,456 B. Each configuration is held to the stack floors of the profile it derives from
(Preview and D: `m17link-lean`).

## The four configurations the brief asks for

| | Lean | Phase 25.1 D | **Preview** | Preview without boot screen |
|---|---:|---:|---:|---:|
| Flash used | 643,784 | 670,764 | **670,992** | 671,340 |
| Flash % | 71.44 | 74.44 | **74.46** | 74.50 |
| Flash free | 257,336 | 230,356 | **230,128** | 229,780 |
| RAM used | 164,584 | 165,320 | **165,320** | 165,320 |
| RAM % | 77.83 | 78.18 | **78.18** | 78.18 |
| RAM free | 46,872 | 46,136 | **46,136** | 46,136 |
| .data | 1,032 | 1,032 | 1,032 | 1,032 |
| .bss | 109,452 | 110,188 | 110,188 | 110,188 |
| .text | 467,140 | 487,732 | 488,404 | 488,184 |
| .rodata | 165,320 | 171,708 | 171,264 | 171,832 |
| UI task stack free | 640 | 640 | **640** | 640 |
| Stack gate | PASS | PASS | **PASS** | PASS |
| Warnings | 0 | 0 | **0** | 0 |

D as recorded in Phase 25.1 was 669,864 B. The 900 B since are the Last heard logic and the Hebrew fixes, which D and
Preview share.

## Gates

| Gate | Requirement | Preview | Result |
|---|---|---|---|
| Flash, planning | ≤ 82 % | 74.46 % | PASS |
| RAM, planning | ≤ 85 % | 78.18 % | PASS |
| Flash reserve | ≥ 32 KiB (32,768 B) free | 230,128 B | PASS |
| RAM reserve | ≥ 8 KiB (8,192 B) free | 46,136 B | PASS |
| Stack gate | `stack_gate.py` against Lean's floors | every task at or above its floor | PASS |
| UI stack | ≥ 384 B free | 640 B | PASS |
| New warnings | 0 | 0 | PASS |
| Reproducible | two clean worktrees, same SHA-256 | `e0fe5ed7…3129` twice ([data/repro.json](data/repro.json)); the matrix build gave the same | PASS |

## Stack, per task (B: size / deepest / free)

Identical in Lean, D and Preview: the new screens run in the UI task within the existing deepest path.

| Task | Size | Deepest | Free |
|---|---:|---:|---:|
| ui | 2,288 | 1,452 | 640 |
| radio | 3,104 | 2,172 | 736 |
| audio | 6,144 | 4,328 | 1,620 |
| host | 3,008 | 1,584 | 1,228 |
| start | 2,560 | 1,668 | 696 |
| dmr | 2,048 | 1,144 | 708 |
| dmrrf | 1,344 | 712 | 436 |
| input | 1,024 | 432 | 396 |
| gps | 1,536 | 352 | 988 |
| timer | 1,024 | 296 | 532 |
| idle | 576 | 260 | 120 |
| start-up | 2,048 | 308 | 1,544 |
| irq | 2,048 | 424 | 1,496 |

## Where the bytes go

| Item | Flash | RAM | How measured |
|---|---:|---:|---|
| Lean → D (E.3 home + Messenger V2) | +26,980 | +736 | D − Lean |
| Last heard logic and Hebrew fixes (in D) | +900 | 0 | D now − D in Phase 25.1 |
| M17 screen | +572 | 0 | Preview − preview-nomenu |
| Boot screen A, against the minimal screen | −348 | 0 | Preview − preview-noboot |
| Boot screen B / C, against A | +304 / +84 | 0 | preview-boot2 / -boot3 − Preview |

## UI depth, allocation, redraw, start-up

| Item | Result |
|---|---|
| Screen stack | 8 frames (`UI_STACK_MAX`). The deepest Preview path, the Write screen, is at depth 5. Chats is at depth 3, as in Phase 25.1. |
| Heap | No allocation in the new code (`malloc`, `calloc`, `realloc` absent; checked by `tests/preview`). The new state is static: the M17 screen has none of its own. |
| Redraw | The home's frames are identical while nothing changes ([PERFORMANCE.md](PERFORMANCE.md)) |
| Start-up | The boot screen adds no wait and buffers nothing. Its drawing time on the radio is NOT VERIFIED. |

## Other profiles

lean, lean-net, integration and daily have the same size in every code and data section as in Phase 25.1;
experimental is 20 B larger (the shared Messenger V2 fixes). All pass their own stack floors with 0 warnings
([PREVIEW_PROFILE.md](PREVIEW_PROFILE.md#other-profiles)).
