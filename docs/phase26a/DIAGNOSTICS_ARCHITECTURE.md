<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: diagnostics architecture

## Principles

- **Off by default.** `CONFIG_M17LINK_DEVDIAG ?= 0`. At 0 the image is byte for byte the image built without overlay
  1400 (checked for lean, lean-net and experimental: [MEMORY_REPORT.md](MEMORY_REPORT.md)).
- **Read only.** Every value comes from an interface the firmware already has
  ([OBSERVABILITY_AUDIT.md](OBSERVABILITY_AUDIT.md)). No address is read, nothing is written, no setting changes.
- **On demand.** A snapshot is taken only when the debug link asks for a section or the Device info screen is open.
  There is no task, no timer and no periodic work.
- **Fixed size, no allocation.** Static structs only; no `malloc`, no FreeRTOS heap use, no recursion.
- **RAM only.** The error log and the collector's state live in `.bss` and start empty at power-on. Nothing is kept
  across a power cycle and nothing is written to flash.
- **Bounded output.** Every debug-link reply fits `DL_REPLY_MAX` (1024 B); a line that would not fit is dropped whole,
  never cut.

## Levels

| `CONFIG_M17LINK_DEVDIAG` | What is built |
|---|---|
| 0 (default) | Nothing |
| 1 minimal | Section 50 `m17_diag`, the Device info screen, the error log |
| 2 full | Level 1, plus `vPortGetHeapStats()`, section 51 `m17_diag_audio`, section 52 `m17_diag_err`, and section 53 `m17_diag_atest` when the build also has the Audio Test (`CONFIG_M17LINK_AUDIO_TEST` from overlay 1300) |

The feature needs `CONFIG_M17LINK_STACK_DIAG=y` (section 49, which the profiles already have); `features.mk` stops the
build with a clear error otherwise. `M17LINK_PROFILE` names the profile on the screen and in `dd.profile`.

## Files

| File | Where it runs | What |
|---|---|---|
| `firmware/rf_tree/core/m17link/m17link_devdiag.h/.c` | radio and host | Snapshot struct, collector (`m17l_diag_begin/clock/finish`), error log, the key=value formatters, the section 53 filter |
| `.../m17link_devdiag_rf.c` | radio | The providers (direct calls into RadioFoundry), the radio's one error log, the section views |
| `.../m17link_devdiag_ui.c/.h` | radio | The Device info screen and its registration interface |
| `.../m17link_devdiag_view.h` | radio | The view functions the debug link calls |
| `firmware/overlays/1400-m17link-device-diagnostics.patch` | radio | `features.mk`, `config.h`, the debug link's section table (50 to 53), the screen table, the screen number, the Hebrew strings, the host simulator hooks |
| `firmware/rf_tree/tests/host/m17lDevDiagTest.c`, `tests/host/sim/m17l_devdiag_sim.c` | host | RadioFoundry host test and simulator glue |
| `tools/device-diagnostics/` | Windows / Linux | Collector, dashboard, launchers |

## Data flow

```
 debug link (host task)           Device info screen (UI task)
          |                                   |
          v                                   v
  m17link_devdiag_view()            m17l_devdiag_screen draw
          \                                  /
           +---- take(): snap_busy guard ---+
                    |
     m17l_diag_begin -> providers (direct calls) -> m17l_diag_finish
     ident, clock, reset, heap, stacks,            (critical section:
     battery, GPS, messages, audio (level 2)        derive events into
                    |                               the error log, copy
                    v                               its summary)
           m17l_diag_snap_t (static, 308 B)
                    |
     m17l_diag_format_main / _audio / _err  ->  key=value text, <= 1024 B
```

- `take()` uses a `snap_busy` flag so the two callers never share the static buffer at the same time; the second one
  is told it is busy: the debug link answers `dd.busy=1` (`da.busy=1`, `de.busy=1`), the screen keeps the values
  it last showed.
- The providers are called directly, not through function pointers, so `make stack-check` resolves every call and
  the static stack bound stays exact. (A providers struct still exists for the host tests and the simulator, compiled
  only with `M17L_DIAG_HOST` or `M17L_DIAG_PROVIDERS`.)
- The error log's lock is a critical section held only while events are derived and its summary copied, never while
  a provider runs.

## Debug-link sections

| Number | Name | Level | Prefix |
|---|---|---|---|
| 49 | `m17_stack` (existing, overlay 0601) | always with STACK_DIAG | `m17_stack.`, `stk.` |
| 50 | `m17_diag` | 1 | `dd.` |
| 51 | `m17_diag_audio` | 2 | `da.` |
| 52 | `m17_diag_err` | 2 | `de.` |
| 53 | `m17_diag_atest` | 2 + Audio Test | `dat.`, `atest.` |

Keys: [TELEMETRY_SCHEMA.md](TELEMETRY_SCHEMA.md).

## What it does not do

No new command, no address or length argument, no memory dump, no write, no flash access, no transmission, no change
of any setting, no background activity, no persistent storage, no network, no location history.
