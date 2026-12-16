<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: memory diagnostics

## At run time (on the radio)

| Value | Source | Level | Meaning |
|---|---|---|---|
| `dd.heap_total` | `configTOTAL_HEAP_SIZE` | 1 | FreeRTOS heap size (heap_4) |
| `dd.heap_free` | `xPortGetFreeHeapSize()` | 1 | Free now |
| `dd.heap_min_free` | `xPortGetMinimumEverFreeHeapSize()` | 1 | Lowest free since power-on: the number that matters for exhaustion |
| `dd.heap_largest` | `vPortGetHeapStats()` | 2 | Largest free block: with free, shows fragmentation |
| `dd.heap_allocs`, `dd.heap_frees` | `vPortGetHeapStats()` | 2 | Successful allocations and frees since power-on |

The collector derives `heap_peak_used_pct` = (total − lowest free) / total and a state: WARN when the lowest free is
below 1024 B (`M17L_DIAG_HEAP_LOW`), which also records a `MEM` warning in the error log once per crossing.

Allocation failures: FreeRTOS heap_4 has no failure counter, and the diagnostics do not add a malloc hook (that would
change every allocation's path). An out-of-heap crash is still visible through the crash record (`dd.crash_kind`).
The collector reports `allocation_failures: null` (not measured), never 0.

## At build time (on the host)

Static RAM and flash use come from the linker and `csky-elf-size`, not from the radio: see
[MEMORY_REPORT.md](MEMORY_REPORT.md). The diagnostics do not try to report `.data`/`.bss` from the radio, because
the build record already holds the exact numbers.

## What the module itself uses

| Object | Size | Where |
|---|---|---|
| Snapshot (`m17l_diag_snap_t`) | 308 B | static, one for the debug link; the screen keeps its own |
| Error log (`m17l_errlog_t`, 16 entries) | 212 B | static |
| Collector state | 40 B | static |
| Task snapshot buffer (`task_stack_t` × 16) | static | not on any task's stack |

No heap use, no allocation, no recursion. Total RAM added per build is measured in
[MEMORY_REPORT.md](MEMORY_REPORT.md) (`.data` + `.bss` difference against level 0).

## Never collected

No memory contents are read or reported: no address, no dump, no stack words, no register values. Only the counters
above.
