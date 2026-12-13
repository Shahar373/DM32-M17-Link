<!-- SPDX-License-Identifier: MIT -->
# Firmware memory audit (Session 2)

DM32: 880 KB flash for the application, 211,456 B of RAM. Numbers are from `build_profiles.sh` (linker summary) and
the build's map file. BUILD_VERIFIED; the radio's heap minimum and stack high-water marks still need reading on
hardware (`view --section tasks`).

## 1. Before and after Session 2

| Profile | Baseline `8d7c583` flash / RAM | Session 2 `fef59f1` flash / RAM | Change | Why |
|---|---|---|---|---|
| `m17link-daily` | 659,572 / 181,616 (85.89 %) | 660,784 / 181,640 (85.90 %) | +1,212 / +24 | TNC status extension (CR-003..006), drain tracking, binding's status callback |
| `m17link-experimental` | 659,576 / 181,616 | 660,788 / 181,640 | +1,212 / +24 | same |
| `daily-rx-only` | 584,352 / 172,784 (81.71 %) | 585,476 / 172,808 (81.72 %) | +1,124 / +24 | same (RX-only fills fewer fields) |
| `m17link-c1a` | 661,572 / 181,816 (85.98 %) | 664,244 / 182,136 (86.13 %) | +2,672 / +320 | the above plus the `m17_c16` view, steal accounting and 40 per-half samples (diagnostic only) |
| `m17link-c1a-ramfft` | n/a | 664,240 / 86.68 % | about +1.2 KB RAM over c1a | the FFT kernels in `.ramfunc` (diagnostic A/B only) |

The release profiles grew by 24 bytes of RAM. No stack, heap or buffer size was changed.

## 2. Where the RAM goes (`m17link-daily`, map file)

| Section | Bytes |
|---|---|
| `.bss` | 119,872 |
| `.rtos_heap` (`ucHeap`: task stacks, queues) | 33,152 |
| `.ram_lo` | 16,556 |
| `.ramfunc` (code that must run from RAM) | 10,292 |
| `.data` | 1,252 |

Largest single objects:

| Object | Bytes | Owner |
|---|---|---|
| `fb_words` | 34,100 | display frame buffer (`gfx.o`) |
| `ucHeap` | 33,152 | FreeRTOS heap |
| `static_codec` | 7,896 | M17 voice codec state (`radio_m17.o`) |
| `state` | 7,168 | vocoder (`vocoder.o`) |
| `app` | 5,496 | M17Link apps (`m17l_rf_glue.o`) |
| `port` | 5,176 | M17Link KISS port (`m17link_rf.o`): RX ring 2,048 + host output 1,800 + TNC |
| `eng` | 2,352 | DMR glue |
| `dlog` ring | 2,048 | debug log |
| `dmrAirQueue` ring | 2,048 | DMR |
| HTTP buffer | 1,536 | network |
| `spk_q` | 1,280 | audio |

## 3. Stack margins (static worst case, `make stack-check`, at `fef59f1`)

| Task | Stack | Deepest | Free (daily) | Free (rx-only) |
|---|---|---|---|---|
| audio | 6,144 | 4,328 | 1,620 | 1,620 |
| host | 3,008 | 1,844 | 968 | 1,016 |
| radio | 3,104 | 2,228 | 680 | 680 |
| dmr | 2,048 | 1,144 | 708 | 708 |
| start | 2,560 | 1,724 | 640 | 640 |
| timer | 1,024 | 296 | 532 | 532 |
| dmrrf | 1,024 | 376 | 452 | 456 |
| ui | 2,064 | 1,440 | 428 | 428 |
| input | 1,024 | 432 | 396 | 396 |
| idle | 576 | 260 | **120** | 120 |
| irq | 2,048 | 424 | 1,496 | 1,496 |

`m17link-c1a` (with the steal hooks) gives the same margins for every task. Unchanged against the baseline. The static check counts 85 functions without a call graph as 64 bytes each and has
two unresolved pointer calls, so these are estimates; the radio's own high-water marks (`health.stack_free.*`) are the
check that counts.

## 4. Toward the 82 % aspiration (not done, evidence needed first)

`m17link-daily` is at 85.90 %; 82 % means freeing about 8.2 KB. Candidates, none applied:

| Candidate | Saves | Evidence needed | Risk |
|---|---|---|---|
| `ucHeap` 33,152 B sized for the STM32 radios plus room | up to a few KB | the radio's minimum free heap over a long soak (`health.heap_min_free`) | heap exhaustion at task creation: never cut without a soak reading |
| KISS port rings (2,048 + 1,800) | about 1-2 KB | the high-water marks under C4 (`m17link` view) | lost host frames |
| Debug log ring 2,048 | up to 1 KB | none technical; it is diagnostic convenience | less log history |
| Frame buffer 34,100 | none without a display change | n/a | n/a |
| Task stacks | **no**: margins above are small (idle 120 B) | | |

External flash was not touched: its memory map and the unused region are not verified.

## 5. Flash

`m17link-daily` 73.33 % of 880 KB: about 234 KB free. Nothing in Session 2 is close to the limit. Diagnostic
switches (`CONFIG_TASK_CPU`, `CONFIG_M17LINK_FFT_RAM`) are off in every release profile.
