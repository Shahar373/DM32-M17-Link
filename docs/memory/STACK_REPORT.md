<!-- SPDX-License-Identifier: MIT -->
# Stack report (Phase 15A)

Source: RadioFoundry's static stack checker (`make stack-check`, `tools/stack_check.py`), run on every matrix image. For each task it sums the frames of the deepest call chain, resolving function-pointer calls from the sources. *free* is what remains of the task's stack after that chain, the port's 68 B overhead and a **128 B safety margin**. So a positive value means the static worst case fits with the margin intact. All values are bytes. The stacks are allocated from the FreeRTOS heap (heap_4, 33,152 B), except `start-up` (main, before the scheduler) and `irq` (2,048 B reserved in `.ram_lo`).

**No stack size, margin or task priority was changed in this phase** (brief §9.7). The lean profiles change only which code is linked, so some deepest chains get shallower.

| Task | Stack | Deepest (B00) | Free B00 integration | B06 privacy off | B09 all adv. DMR off | B15 all IP off | **B18 lean** | **B19 lean-net** | B20b lean-net TCP 1 | B20c lean, crash report off | Entry |
|---|---|---|---|---|---|---|---|---|---|---|---|
| start | 2,560 | 1,724 | 640 | 684 | 696 | 640 | 696 | 696 | 696 | 660 | `startup_task`, core/app/app.c:188 |
| host | 3,008 | 1,908 | 904 | 904 | 904 | 1,228 | 1,228 | 904 | 912 | 1,228 | `hostlink_task`, core/hostlink/hostlink.c:840 |
| input | 1,024 | 432 | 396 | 396 | 396 | 396 | 396 | 396 | 396 | 396 | `input_task` |
| radio | 3,104 | 2,228 | 680 | 736 | 736 | 680 | 736 | 736 | 736 | 700 | `radio_task` |
| ui | 2,064 | 1,476 | 392 | 392 | 392 | 392 | 416 | 416 | 416 | 416 | `ui_task` |
| audio | 6,144 | 4,328 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | 1,620 | `audio_task` |
| dmr | 2,048 | 1,144 | 708 | 708 | 708 | 708 | 708 | 708 | 708 | 708 | `dmr_task` |
| **dmrrf** | 1,024 | 752 | **76** | 116 | 116 | **76** | **116** | **116** | 116 | 80 | `rf_task_fn`, platform/hrc7000/dmr_rfburst.c:236 |
| gps | 1,536 | 352 | 988 | 988 | 988 | 988 | 988 | 988 | 988 | 988 | `gps_task` |
| timer | 1,024 | 296 | 532 | 532 | 532 | 532 | 532 | 532 | 532 | 532 | FreeRTOS timers |
| idle | 576 | 260 | 120 | 120 | 120 | 120 | 120 | 120 | 120 | 120 | FreeRTOS idle |
| start-up (main) | 2,048 | 308 | 1,544 | 1,544 | 1,544 | 1,544 | 1,544 | 1,544 | 1,544 | 1,544 | before the scheduler |
| irq | 2,048 | 424 | 1,496 | 1,496 | 1,496 | 1,496 | 1,496 | 1,496 | 1,496 | 1,496 | 15 handlers, one at a time |

Every task fits in every measured row. The full per-row lists are in each row's `stack.txt` and in [BUILD_MATRIX.md](BUILD_MATRIX.md) §5.

## Observations

- **dmrrf** has the least headroom. Its deepest chain passes through the tick hook's stack check into the crash capture path (`vApplicationStackOverflowHook > crash_rtos > soft_capture > crash_commit`). With privacy off, the chain loses a frame and the headroom grows from 76 to 116 B. The crash path stays in every profile because it is a safety feature.
- **host** gains 324 B when the IP stack goes (B15, B18): PPP and HTTP handling run on the host-link task. `HOSTLINK_TASK_STACK` (752 words) follows `CONFIG_DEBUGLINK`, not networking, so the stack itself is unchanged.
- **audio** (6,144 B, the largest) keeps 1,620 B. The Codec 2 1600 encoder runs here, and no lean change touches it.
- **ui** has 392-416 B. The Hebrew editor and the messenger screens run on it. Moving the qsync answer buffer onto a stack was rejected for this reason ([STRUCTURAL_OPTIMIZATIONS.md](STRUCTURAL_OPTIMIZATIONS.md) §9.5).

## What was not done, and why

- No stack was reduced, although lean frees up to 324 B on `host`. A static analysis cannot see every indirect call path, and only one physical heap reading exists (6,776 B free). Reductions wait for the hardware high-water marks.
- No pressure was moved from static RAM to stacks.

## Hardware measurement plan

DebugLink `view --section tasks` reports each task's high-water mark. Read it on integration, lean and lean-net at the points listed in [STRUCTURAL_OPTIMIZATIONS.md](STRUCTURAL_OPTIMIZATIONS.md) §9.6, over two power cycles. A stack may be reduced only if the measured high-water mark plus the static margin stays below the new size in every run, and only with Session 2's agreement for the tasks it owns.
