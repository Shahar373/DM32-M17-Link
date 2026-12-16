<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: stack diagnostics

## Short answer

**Yes, runtime stack high-water marks are genuinely supported on the DM-32UV build**, for every task FreeRTOS creates
(up to 16 tracked) and for the IRQ stack. They come from existing RadioFoundry code (section 49 `m17_stack`, overlay
0601). Phase 26A reads them; it adds no new stack instrumentation.

They are **runtime marks**: the deepest use *seen since power-on* on that radio. They are not a proof of a bound. The
bound is the **static** `make stack-check` and the stack gate (`firmware/stack_floors.json`), which stay the authority.
No runtime mark has been read from a real radio in this phase (no hardware access): every runtime number in this
repository is SYNTHETIC until hardware test B4 is run.

## How the runtime mark works (source: the pinned RadioFoundry tree)

| Piece | Where | What |
|---|---|---|
| Stack painting | `platform/hrc7000/FreeRTOSConfig.h`: `configCHECK_FOR_STACK_OVERFLOW 2` | FreeRTOS fills each new task stack with a known pattern |
| Task registry | same file: `traceTASK_CREATE(tcb)` → `task_stack_created()` (`core/app/task_stack.c`) | Every created task is recorded, up to `TASK_STACK_MAX` 16; more are counted as `untracked` |
| High-water mark | `INCLUDE_uxTaskGetStackHighWaterMark 1`; `task_stack_snapshot()` | Untouched pattern words × `sizeof(StackType_t)` (4) = **free bytes** at the deepest point so far |
| IRQ stack | `platform/hrc7000/irq.c`: `hrc_irq_stack_free()` | The painted IRQ stack's untouched words × 4 = free bytes |
| Report | debug link section 49 `m17_stack` (`stk.<task>=<bytes>`, `m17_stack.irq_free`) | The collector reads it; section 50 adds a summary (`dd.stk_min_free`, `dd.stk_min_task`, `dd.stk_warn`) |

Units are **bytes** everywhere (`m17_stack.units=bytes`). A free count of 0 means the pattern was overwritten to the
end: treat it as an overflow, not as "unknown".

## Which tasks are measurable

Every task that FreeRTOS creates through `xTaskCreate`/`xTaskCreateStatic` on the DM32 build. For the lean profile,
the tasks the stack check and section 49 name are:

`start`, `host`, `input`, `radio`, `ui`, `audio`, `dmr`, `dmrrf`, `gps`, `Tmr_Svc`, `IDLE` (11 tasks), plus the IRQ
stack.

The static check names two of them by their function: `prvTimerTask` is `Tmr_Svc` and `prvIdleTask` is `IDLE`.
It also checks the start-up stack (`main`, before the scheduler) and the IRQ stack.

Other profiles add tasks of their own (network builds, for example); all are tracked while 16 or fewer exist.

Not reported at run time: the start-up stack used before the scheduler starts. The static check covers it
(`--startup-stack-symbols`); section 49 does not.

## Runtime versus static, side by side

| | Runtime mark (this phase reads it) | Static bound (`make stack-check`, the gate) |
|---|---|---|
| Source | Painted stack on the running radio | Call graph and frame sizes from the compiler (`-fcallgraph-info=su`) |
| Means | Deepest use seen so far on that radio | Worst case over every call path the tool can resolve |
| Can be | Lower than the worst case (a path not yet taken) | Pessimistic (paths that never run together) |
| Proves a bound | **No** | Yes, for resolved calls (function pointers need `tools/stack_check_edges.txt`) |
| Where in Phase 26A | Section 49/50, Device info "Stack lowest", dashboard bar chart | [MEMORY_REPORT.md](MEMORY_REPORT.md), `docs/phase26a/data/build_variants.json` |
| Labeled | SYNTHETIC (fixtures) until a radio is read; then HARDWARE | HOST |

The dashboard and the reports always say which kind a stack number is.

## What Phase 26A changed for stacks

- The diagnostics call their providers directly instead of through function pointers. With pointers, the static check
  had to assume every matching function could be called, which put a false 288 B overrun on the UI task. With direct
  calls the static result is exact and the gate passes with the same margins as before (UI 640 B free on lean).
- The task snapshot buffer (`stk_buf`, 16 entries) is static, not on the UI task's stack.
- No stack size, floor or threshold was changed.

## Limits

- A runtime mark only covers what has happened since power-on. A rarely used path (an error path, a long message) may
  not have run yet. Hardware test H3 compares marks after 8 hours.
- The 16-task limit: more tasks are counted in `m17_stack.untracked`, not measured.
- Stack painting costs a little time at task creation (already part of RadioFoundry; nothing added).
