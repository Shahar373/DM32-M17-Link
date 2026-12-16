# Phase 27A stack report (BUILD, static analysis)

**Evidence class: BUILD (static call-graph analysis).** Not a runtime measurement: no radio ran this image. The
runtime check on the radio is Phase 27B test K1 (Device info shows each task's measured high-water free bytes).

## Method

`make stack-check` (`tools/stack_check.py`) reads the compiler's `-fstack-usage` frames and the call graph of the linked
image and reports, per FreeRTOS task, the deepest static path. **free = stack − deepest − 128 B margin**; frame overhead
is inside "deepest". Functions without a call graph entry (103) are each counted at 64 B, and one call through an
unresolved pointer (`hrc7000_audio_bits`) is listed. Recursion is not followed. The method over-estimates (it adds up
paths that cannot all happen together); see the radio task below.

The gate (`tools/fwmatrix/stack_gate.py`) fails a profile when a task's free bytes fall more than the 32 B tolerance
under its floor in `firmware/stack_floors.json`, or the UI task under 384 B.

## The `m17link-preview` floors (new in Phase 27A)

Policy of the file: measured free bytes minus 32 B, UI never below 384 B, floors only rise. For the Preview each task's
floor is **the larger of the `m17link-lean` floor and the RC1 build's measured free bytes minus 32 B**. That gives
exactly the Lean floors (Lean's floors already equal Lean's measurements minus 32, and RC1 measures the same as Lean on
every task but the radio task). For the radio task this is the stricter choice: RC1 measures 716 B, policy would allow
684 B, the floor stays at Lean's **704 B**. No existing floor was changed.

<!-- tables: begin -->
## Static free bytes per task (generated)

Free = stack − deepest static path − 128 B margin (`make stack-check`, `tools/stack_check.py`). Floors from `firmware/stack_floors.json`.

| Task | stack B | lean free | A | B | C | **D (RC1)** | E | F | preview floor | D − floor |
|---|---|---|---|---|---|---|---|---|---|---|
| radio | 3104 | 736 | 736 | 716 | 736 | **716** | 716 | 716 | 704 | 12 |
| ui | 2288 | 640 | 640 | 640 | 640 | **640** | 640 | 640 | 608 | 32 |
| audio | 6144 | 1620 | 1620 | 1620 | 1620 | **1620** | 1620 | 1620 | 1588 | 32 |
| host | 3008 | 1228 | 1228 | 1228 | 1228 | **1228** | 1228 | 1228 | 1196 | 32 |
| input | 1024 | 396 | 396 | 396 | 396 | **396** | 396 | 396 | 364 | 32 |
| dmr | 2048 | 708 | 708 | 708 | 708 | **708** | 708 | 708 | 676 | 32 |
| dmrrf | 1344 | 436 | 436 | 436 | 436 | **436** | 436 | 436 | 404 | 32 |
| gps | 1536 | 988 | 988 | 988 | 988 | **988** | 988 | 988 | 956 | 32 |
| start | 2560 | 696 | 696 | 676 | 696 | **676** | 676 | 676 | 664 | 12 |
| prvTimerTask | 1024 | 532 | 532 | 532 | 532 | **532** | 532 | 532 | 500 | 32 |
| prvIdleTask | 576 | 120 | 120 | 120 | 120 | **120** | 120 | 120 | 88 | 32 |
| start-up | 2048 | 1544 | 1544 | 1544 | 1544 | **1544** | 1544 | 1544 | 1512 | 32 |
| irq | 2048 | 1496 | 1496 | 1496 | 1496 | **1496** | 1496 | 1496 | 1464 | 32 |
<!-- tables: end -->

## The radio task: 716 B free (floor 704 B), reviewed

**Task.** `radio_task` (`core/radio/radio_task.c:511` in the RadioFoundry tree), a 3104 B stack, the same size in every profile. It owns the radio state machine, scanning, tuning and the M17
voice poll.

**Deepest static chain (2088 B of frames + 104 B overhead = 2192 B):**

```
radio_task 204 > radio_sm_request 292 > scan_start 188 > scan_step > scan_stop 100 > dual_tune 272 > enter_vfo 28
> tune 56 > air_begin 4 > m17_configure_loaded 64 > radio_m17_poll 172 > m17VoicePoll 16 > diag_stop 12
> stream_stop 12 > stop 8 > spk_aux_reset 8 > scan_usable 76 > channel_read 12 > codeplug_channel 72
> codeplug_tag_apply 28 > codeplug_tag_read 20 > codeplug_kv_get 32 > codeplug_kv_next 76 > check_flash 72 > rd 4
> give 8 > xQueueGenericSend 48 > xTaskResumeAll 36 > xTaskIncrementTick 36 > vApplicationTickHook 4
> hrc_irq_stack_check 4 > vApplicationStackOverflowHook 4 > crash_rtos 4 > soft_capture 36 > crash_commit 12
> put_tasks 28 > hal_crash_task_where 16 > crash_stack_return 24
```

**What Phase 27A adds to it.** The Audio Test (overlay 1300) adds the `diag_stop` frame in `m17VoicePoll` (the
diagnostic route's stop: 12 B plus alignment). Phase 22C reported the same effect (736 → 716 B). The device
diagnostics (overlay 1400) add **nothing** to the radio task: their collectors run in the host task (debug link) and
the UI task (Device info). Overlay 1500 changes only menus and the host test Makefile.

**Is the deepest chain feasible?** Its last 168 B (from `xTaskIncrementTick` on) are not reachable in task context.
In FreeRTOS V11.3.1 `xTaskResumeAll` replays pended ticks with `xPendedTicks` still non-zero (tasks.c 4151–4171), and
`xTaskIncrementTick` calls the tick hook only when `xPendedTicks == 0` (tasks.c 5004). So the
`vApplicationTickHook > … > crash_stack_return` tail, which the static tool appends to the task's chain, runs only
from the tick interrupt (on the IRQ stack, 1496 B free). Without that tail the radio task's real worst case is about
**884 B** free. This is a SOURCE REVIEW argument; the floor was **not** lowered because of it: the gate still uses
the conservative 716 B.

**Combined margin.** 716 B static (≈ 884 B feasible) against a 128 B margin already subtracted: the radio task keeps
at least 844 B of real headroom on the static method's own terms. RC1 = Lean − 20 B on this task.

The raw `make stack-check` output of the RC1 build is in `data/stack_check_D.txt`.

## The other tasks

| Task | RC1 free | Change against Lean | Why |
|---|---|---|---|
| ui | 640 | 0 | Audio Test and Device info screens use the existing list/body path; their frames are below the Home E.3 path |
| audio | 1620 | 0 | The Audio Test's pool is static (.bss), not on the stack |
| host | 1228 | 0 | Section 50–53 formatters write into the reply buffer, frames below the existing debug-link view path |
| dmrrf | 436 | 0 | Not touched |
| start | 676 | −20 | `startup_task > radio_core_start > radio_sm_init > enter_vfo > … > m17VoicePoll > diag_stop > …`: the same `diag_stop` frame and the same infeasible tick-hook tail as the radio task; 12 B over its floor (664 B, unchanged from Lean) |
| input, dmr, gps, timers, idle, start-up, irq | as Lean | 0 | Not touched |

**Not claimed:** that the static numbers are what the radio will measure. Phase 27B K1/K3 compare Device info's
runtime high-water marks with this report.
