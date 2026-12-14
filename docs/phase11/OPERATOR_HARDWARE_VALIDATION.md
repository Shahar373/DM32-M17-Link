<!-- SPDX-License-Identifier: MIT -->
# Phase 11 integration firmware on the operator's DM32: operator-reported validation

Reported by the operator on 2026-12-14. The coding agent did not flash, read or touch the radio. Everything below is
the operator's own report, recorded as received. Label: **HARDWARE_VERIFIED (operator-reported)** for the listed
items only.

## Image

- Branch commit: `b07c0f6`, profile `m17link-integration`.
- Application SHA256: `38735cd869c8c04720bc91c1bd1723a63363cac5336cb745f46a3012601c38bb`.
- Full program-flash readback verified against the image. Bootloader unchanged. Original codec verified.

## Passed on the radio

Boot splash; Home screen; Hebrew menus; Hebrew text input; quick replies; local messaging UI; DebugLink; Codec 2
3200 golden CRC; Codec 2 1600 golden CRC (`0xdf13a4ab`).

## Measured at run time (after several benchmarks)

| Value | Measured | Compare |
|---|---|---|
| Heap free / minimum | 6776 B / 6776 B | no heap shrink during the benchmarks |
| UI task stack free | 724 B | the static estimate (MEMORY_REPORT.md, CI gate) was 392 B: the estimate is conservative |
| Audio task stack free | 4360 B | |
| Host task stack free | 1516 B | |
| Watchdog maximum gap / timeout | 2396 ms / 4000 ms | 60 % of the timeout, during Codec 2 benchmarks |
| Crash record valid | 0 | no crash recorded |
| Codec 2 1600 decode, peak / mean | 1,612,464 / 1,165,525 ticks | per the operator's DebugLink benchmark |

## Not validated yet

- No M17 message has been received over RF (by the radio or by the SDR receiver of Phase 12).
- No RF transmission test is part of this report.
- The watchdog gap of 2.4 s is within the 4 s timeout but is the largest margin consumer; it is worth watching when
  RF reception and the UI run together.
