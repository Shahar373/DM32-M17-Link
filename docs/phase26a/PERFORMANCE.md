<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: performance

Kind: **HOST** and **SYNTHETIC**. No timing was measured on a radio.

## Firmware module (host build of the same C code)

From `tests/device_diagnostics/c/run.sh` and RadioFoundry's `m17lDevDiagTest` (20,000 cycles; each cycle takes a
snapshot from synthetic providers, derives the error-log events and formats sections 50, 51 and 52):

| Figure | Value |
|---|---|
| Time per cycle, plain `-O2` build, idle machine | about 14 µs |
| Same, while firmware builds ran in parallel | 24 to 70 µs |
| Same, `-O1` with ASan and UBSan | about 57 µs |
| Widest reply seen, section 50 / 51 / 52 | 872 / 397 / 775 B of 1024 |
| Section 53 at the widest values of all 22 keys | 608 B |
| Section 53 with PR #17's real module (zeroed instance) | 453 B |

The radio's CPU (C-SKY CK803S) is slower than the host, and the radio's providers call into RadioFoundry (heap walk at
level 2, task list). The snapshot runs only on request; a Device info screen left open refreshes at most once per second.

Interrupts are held off only while the error log is updated and its summary copied (a 212 B copy and up to 16 entry
comparisons), never while a provider runs.

## Host collector

`devdiag.py stress` (10,000 cycles of parse, snapshot, report text and comparison over synthetic, damaged and hostile
answers), Python 3.13 on Linux, data in `docs/phase26a/data/`:

| Run | Cycles | Exceptions | Time per cycle | Largest snapshot JSON | Memory |
|---|---|---|---|---|---|
| seed 26 (default) | 10,000 | 0 | 2.23 ms | 7,804 B | stable (traced end 82.6 KB, peak 120.6 KB) |
| seed 2026 | 10,000 | 0 | 2.28 ms | 7,767 B | stable (end 72.1 KB, peak 108.1 KB) |

A real collection is dominated by the serial round trips: seven requests, each one debug-client process with a 10 s
timeout. Not measured with a radio.

## Build time

Not measurably affected: three small C files at levels 1 and 2, none at level 0.

Memory figures: [MEMORY_REPORT.md](MEMORY_REPORT.md).
