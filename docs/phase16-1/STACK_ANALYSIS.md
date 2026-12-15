<!-- SPDX-License-Identifier: MIT -->
# Stack analysis (Phase 16.1B)

**Kind: STATIC ANALYSIS and BUILD.** All figures come from RadioFoundry's static checker (`make stack-check`,
`tools/stack_check.py`) run on the linked images. That checker reports a worst case per task. No figure here was measured
on a radio. The runtime counterpart is the `m17_stack` view section ([RUNTIME_DIAGNOSTICS.md](RUNTIME_DIAGNOSTICS.md)),
**NOT HARDWARE VERIFIED**.

## 1. Targets and result

**How to read "free".** The checker computes `free = stack − (deepest chain + 68 B port overhead + 128 B margin)`
(`tools/stack_check.py`). So a free figure is what is left **after** a 128 B safety margin. "Every task fits" means
every free figure is ≥ 0. On a radio, a task's high-water mark should show at least its free figure plus 128 B.

| Task | Phase 16 free (integration) | Target (brief) | Phase 16.1 free (integration / lean) | Met |
|---|---:|---:|---:|---|
| ui | 416 B | ≥ 640 B | **640 / 640 B** (experimental: 628 B) | Yes (experimental 12 B short, see 4.3) |
| dmrrf | 76 B | ≥ 384 B | **396 / 436 B** | Yes |
| every other task | unchanged | ≥ 0 B after the 128 B margin | unchanged | Yes (the lowest is idle, 120 B, see 4.4) |

The checker's verdict "every task fits" holds for all 20 profiles. The full per-task tables before and after are in
[MEMORY_COMPARISON.md](MEMORY_COMPARISON.md). The data is in `data/baseline_matrix.json` and `data/final_matrix.json`.

## 2. The change: overlay 0600 (`CONFIG_M17LINK_STACK_MARGIN`)

| Item | Before | After | Cost |
|---|---:|---:|---:|
| ui task stack (`UI_TASK_STACK_WORDS`) | 516 words (2064 B) | 572 words (2288 B) | +224 B |
| dmrrf task stack (`RF_TASK_STACK`) | 256 words (1024 B) | 336 words (1344 B) | +320 B |
| FreeRTOS heap (`configTOTAL_HEAP_SIZE`) | 33,152 B | 33,696 B | +544 B |

- The task stacks are allocated from the FreeRTOS heap (`xTaskCreate`). The heap grows by exactly the stack growth, so
  `heap_free` and `heap_min_free` after start-up are unchanged.
- The switch is on in `m17link-daily` and every profile built from it (c1a, msg-long, integration, lean, lean-net), and
  in `m17link-experimental`. It is off in the RX-only and lab profiles. With the switch off, the images are byte for byte
  identical to before (checked on `m17link-lean`: SHA-256 `5f36d39…` with and without the overlay).
- Both defines already existed upstream behind `#ifndef`, or now do (`RF_TASK_STACK` in `platform/hrc7000/dmr_rfburst.c`,
  `M17LINK_HEAP_EXTRA` in `boards/dm32/freertos_board.h`). No RadioFoundry logic changed.

### Why a size increase, and not smaller frames

- **ui.** The deepest ui chain is RadioFoundry's dual-watch home screen: `ui_draw_home` (288 B frame) →
  `ui_draw_home_dual` (252 B) → `dual_pane` (268 B) → text drawing (240 B), 1452 B deep. M17Link's own UI chains
  reach about 1150 B (`ui_m17a_tick` is 984 B deep). Smaller frames in M17Link code cannot raise the ui figure. Changing the
  upstream draw code would fork RadioFoundry for 64 B frames.
- **dmrrf.** The deepest chain is upstream code with small frames: scan → codeplug read → flash → queue → the
  crash-capture path. No single frame is worth a fork.

## 3. What the checker counts, and what it does not

| Item | How it is handled | Effect on the figures |
|---|---|---|
| Interrupts | C-SKY CK803S on this port runs interrupts on a separate 2 KB IRQ stack and does not nest them. The checker reports `irq` on its own (1496 B free) | Task figures need no ISR allowance |
| FPU context | `-msoft-float`: no FP registers are saved | None |
| Port context save | 68 B per task, included by the checker | Included |
| Preemption | A preempted task's context goes on its own stack (the 68 B above). No other task's frames do | Included |
| Indirect calls | 2 unresolved (`dmrPrivacyApplyBurst`, `hrc7000_audio_bits`). 91 functions with no call graph are counted as 64 B each | Upper bound; could understate only if one of those is deeper than 64 B |
| Recursion | counted once | Could understate a recursive path; none is on the deepest chains |

### 3.1 An infeasible edge (finding, not applied)

The checker's graph contains `xTaskResumeAll → xTaskIncrementTick → vApplicationTickHook` on every task. In FreeRTOS
V11.3.1, `xTaskResumeAll` calls `xTaskIncrementTick` only to replay pended ticks, and the tick hook runs there only
when `xPendedTicks == 0`. That cannot hold inside the replay loop, so the path cannot run on a task stack.

`tools/firmware-validation/stack_refine.py` re-runs the upstream checker with that edge removed for task roots (the
`irq` root keeps it) and checks that the kernel guard is still in the source. The gain is only **12 B** per task, because
`configASSERT → crash_assert → soft_capture → crash_commit` is a feasible path of almost the same depth. The official
figures stay the reference. The refined ones are recorded in `tools/firmware-validation/data/stack_expected.json`
and labeled as such.

## 4. Findings

### 4.1 The crash-capture path is the real cost

About 170 B of the deepest chain in dmrrf, timer and idle is the assert → crash capture path. That path must stay
(crash reporting is a protected function), so it was not trimmed.

### 4.2 No regression in other tasks

The host task kept 1228 B free in lean after the `m17_stack` view section was added. The section's 320 B snapshot array
sits on the host task's stack, inside the existing margin.

### 4.3 experimental ui: 628 B

`m17link-experimental` already had 12 B less ui headroom than integration before this phase (404 B against 416 B), so the same increase gives 628 B, 12 B short of 640 B. This is
category D (owner decision). 12 more words cost 48 B of RAM in that profile only. It was left as it is, because
experimental is not the daily or lean image.

### 4.4 Idle: 120 B

The idle task is RadioFoundry's `configMINIMAL_STACK_SIZE` (144 words on this port) and has 120 B free after the 128 B
margin in every profile: the lowest figure, but within the rule. Its deepest path is the kernel's `configASSERT` →
crash capture. M17Link adds nothing to it. It is left unchanged (category B).

### 4.5 CI gate

`firmware/stack_floors.json` floors (measured − 32 B) were raised to the new figures with `stack_gate.py --make`. They
were only raised, never lowered. A later change that eats the new headroom fails CI.

## 5. Not done

- LTO was tried to reduce frames and size. It fails at link (newlib syscall stubs `_sbrk`, `_write` and others become
  undefined), so its numbers are not valid. Category C, not adopted.
- No figure was measured on a radio.
