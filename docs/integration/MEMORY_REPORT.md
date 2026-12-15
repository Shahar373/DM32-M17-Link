> **Superseded (Phase 16).** Phase 9 record. Current: [docs/phase16/MEMORY_REPORT.md](../phase16/MEMORY_REPORT.md).

<!-- SPDX-License-Identifier: MIT -->
# Memory and stack report (Phase 9.8)

Static figures from the integrated builds (`firmware/scripts/build_profiles.sh`, csky-elf-gcc 14.2.0) and the static
stack check (`make stack-check`, RadioFoundry's call-graph tool, port overhead 68 B, margin 128 B). Runtime
high-water marks need the radio and are not measured here. The image may use 880 KB (901,120 B) of flash and
211,456 B of RAM (the linker's regions; daily uses 75.33 % and 86.80 %).

## Flash and RAM

| Profile | Flash | RAM | vs the temporary combined baseline (flash / RAM) |
|---|---:|---:|---|
| m17link-daily | 678,776 | 183,536 | +3,708 / +720 (675,068 / 182,816) |
| m17link-integration | 722,256 | 184,032 | new profile |
| m17link-experimental | 721,784 | 184,032 | +4,452 / +712 (717,332 / 183,320) |
| m17link-c1a | 682,232 | 184,032 | +3,704 / +720 (678,528 / 183,312) |
| m17link-c1a-ramfft | 682,228 | 185,192 | +3,704 / +720 (678,524 / 184,472) |
| m17link-msg-long | 679,528 | 186,456 | +4,296 / +1,504 (675,232 / 184,952) |
| daily-rx-only | 586,992 | 173,000 | (not in the baseline list) |

How daily got there, measured at each step:

| Step | Flash | RAM |
|---|---:|---:|
| The three merges (identical to Session 2's temporary combined baseline) | 675,068 | 182,816 |
| `279cdc3`: message limits, quick reply ids, QR_GET/QR_SET | 677,900 (+2,832) | 183,368 (+552: `qsync` 236 B in `.data`, `qsync_out` 220 B, the rest alignment and TNC state) |
| Final: host TX state (overlay 0300), link quality halving, `-Wenum-compare` fix | 678,776 (+876) | 183,536 (+168) |

In `m17link-msg-long` the exchange holds 628 + 612 B, because the record carries 12 replies of 48 B.

The integration profile adds every reviewed radio UI switch to daily (43,480 B flash: the code and data of those
switches) and 496 B RAM.

## Stack margins (free bytes, static worst case)

| Task | Previous | daily | integration | experimental | c1a | c1a-ramfft | msg-long | rx-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| UI | 400 (msg-long 340) | 392 | 392 | 392 | 392 | 392 | 332 | 428 |
| Audio | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 |
| Host | 948 | 948 | 948 | 948 | 948 | 948 | 948 | 1,016 |
| Radio | 680 | 680 | 680 | 680 | 680 | 680 | 680 | 680 |
| DMR | 708 | 708 | 708 | 708 | 708 | 708 | 708 | 708 |
| Input | — | 396 | 396 | 396 | 396 | 396 | 396 | 396 |
| Idle | 120 | 120 | 120 | 120 | 120 | 120 | 120 | 120 |

Every task fits in every profile. The UI task lost 8 B (the deepest path is the messages screen with the byte counter
and the route check). No stack size was changed: none was reduced to recover memory and none was raised.

## Hebrew static scratch buffers: ownership and reentrancy

| Buffer | Where | Callers |
|---|---|---|
| `vis[160]` | `core/ui/gfx.c` (the visual-order line) | `gfx_text*`, called only from `core/ui/*` and `core/m17link/m17link_ui.c` |
| work struct `w` | `core/ui/m17h_text.c` (bidi runs, wrapping) | `m17h_*` text functions, called only from the same UI draw code |

Every caller runs in the UI task: the draw functions are reached only from `ui_task` (`core/ui/ui.c`). The debug link
screenshot reads the frame buffer and does not draw. No ISR and no other task draws text. The buffers are therefore
not reentrant and do not need to be: one task owns them. A future caller outside the UI task (for example drawing in
the host task) would need its own buffer. Recorded as a constraint in KNOWN_ISSUES.md; no code change was needed.

## Optimization candidates (prioritized, none applied)

| # | Candidate | Expected saving | Risk |
|---|---|---|---|
| 1 | Move `qsync` from `.data` to `.bss` and set its lock pointer at start-up | 236 B flash (628 B in msg-long) | Low: one init call before the TNC starts |
| 2 | Encode the QR_GET reply straight into the TNC's reply buffer instead of `qsync_out` | 220 B RAM (612 B in msg-long) | Medium: the copy-outside-the-lock rule must stay; needs a host-task-only buffer |
| 3 | Measure the FreeRTOS heap minimum (`xPortGetMinimumEverFreeHeapSize`) on the radio, then size `ucHeap` (33,152 B) to it plus a margin | possibly several KB | Needs hardware evidence first; too small a heap fails at runtime |
| 4 | msg-long: keep the 160 B store only for received messages and 80 B for sent ones | part of the 2,056 B the long store adds to `app` | Medium: changes the store layout and the save image version |

The UI frame buffer (`fb_words`, 34,100 B) and the vocoder state (7,168 B) are RadioFoundry's and are not candidates
here.

## RAM FFT

`CONFIG_M17LINK_FFT_RAM` stays only in `m17link-c1a-ramfft`, the diagnostic B image (+1,160 B RAM). No other profile
enables it.
