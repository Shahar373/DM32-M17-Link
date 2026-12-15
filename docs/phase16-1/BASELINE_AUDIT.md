<!-- SPDX-License-Identifier: MIT -->
# Baseline audit (Phase 16.1A)

**Kind: BUILD and STATIC ANALYSIS.** Baseline commit `4f93987` on `develop` (the Phase 16 merge), with a clean tree.
RadioFoundry main `606f3fe` + PR 1593 `56417e3e` (`firmware/upstream.lock`, not changed). Toolchain csky-elf-gcc
14.2.0. Every profile was built at the baseline before any change: 20/20 built, 0 warnings
([data/baseline_matrix.json](data/baseline_matrix.json)). The stack figures match the Phase 16 reports exactly.

## 1. Profiles

`firmware/scripts/build_profiles.sh` builds 20 profiles; `firmware/profiles.md` describes them.

| Group | Profiles | Purpose |
|---|---|---|
| Daily and lean (RX+TX, M17Link UI) | `m17link-daily`, `m17link-integration`, `m17link-lean`, `m17link-lean-net`, `m17link-c1a`, `m17link-c1a-ramfft`, `m17link-msg-long`, `m17link-experimental`, `m17link-daily-5b`, `m17link-experimental-5b` | the images an operator would run |
| RX-only | `daily-rx-only`, `daily-rx-only-novoice`, `daily`, `daily-no-kiss`, `daily-aprs`, `lab-rx-only` | receive-only builds; `daily-rx-only-novoice` is the released image |
| Lab and reference | `baseline`, `m17-voice`, `m17-voice-packet`, `m17-full-exp` | upstream-only and feature-ladder builds |

## 2. Overlays

36 patches in `firmware/overlays/`, applied in name order. Phase 16.1 added two:

| Range | Area |
|---|---|
| 0001-0008 | RX-only lab build, KISS host data path, TX guard, Codec 2 1600, M17Link apps, C1a scheduler and DSP |
| 0100-0104 | C1a preemption, stream status, FFT in RAM A/B, stream refusal, long messages |
| 0200-0206 | Radio UI: Hebrew text, home layouts, menus, splash, keypad input, message extras, Hebrew menus |
| 0300-0310 | Host TX state, simulator, link quality, splash, Hebrew coverage, messaging UX, voice-message simulator, Hebrew row fit, identity test, CSMA diagnostics, message reasons |
| 0500-0502 | Lean: include guards, no roaming tool, data core guard |
| **0600** (new) | Stack margin: ui +224 B, dmrrf +320 B, heap +544 B (`CONFIG_M17LINK_STACK_MARGIN`) |
| **0601** (new) | `m17_stack` view section 49 (`CONFIG_M17LINK_STACK_DIAG`) |

Our own sources are copied into the tree by `sync_tree.sh` (`firmware/rf_tree`, `firmware/apps`, host interface, KISS,
Codec 2 1600).

## 3. RTOS configuration (DM32, `platform/hrc7000/FreeRTOSConfig.h`)

| Item | Value |
|---|---|
| Kernel | FreeRTOS V11.3.1, heap_4 |
| Heap (`configTOTAL_HEAP_SIZE`) | 32 KiB + 384 B (baseline); + 544 B with the stack margin |
| Preemption | on, 1000 Hz tick, 7 priorities |
| Stack overflow check | method 2 (pattern check at context switch) |
| `configASSERT` | `crash_assert(__LINE__)`: a crash capture, then restart |
| Timers | on, timer task stack 256 words |
| CPU | C-SKY CK803S, `-msoft-float` (no FP context) |
| Interrupts | separate 2 KB IRQ stack, not nested |

## 4. Tasks (DM32)

| Task | Created in | Priority | Stack (baseline) | Static free (integration, baseline) |
|---|---|---:|---:|---:|
| start | `core/app/app.c` | 5 | 2560 B | 640 |
| host | `core/hostlink/hostlink.c` | 3 | 3008 B | 904 |
| input | `core/input/input_task.c` | 3 | 1024 B | 396 |
| radio | `core/radio/radio_task.c` | 4 | 3104 B | 680 |
| ui | `core/ui/ui.c` | 1 | 2064 B | **416** |
| audio | `platform/hrc7000/audio_pcm.c` | 5 | 6144 B | 1620 |
| dmr | `platform/hrc7000/dmr_glue.c` | 5 | 2048 B | 708 |
| dmrrf | `platform/hrc7000/dmr_rfburst.c` | 6 | 1024 B | **76** |
| gps | `platform/hrc7000/gps_hrc.c` | 1 | 1536 B | 988 |
| Tmr Svc | kernel | 6 | 1024 B | 532 |
| IDLE | kernel | 0 | 576 B | 120 |

Free figures are after the checker's 128 B margin. The baseline's weak points were ui (416 B, against the 640 B target)
and dmrrf (76 B, against the 384 B target and the lowest of all tasks).

## 5. Memory ownership map (lean, baseline)

| Owner | Largest objects | Bytes |
|---|---|---:|
| RadioFoundry display | `fb_words` (frame buffer) | 34,100 |
| FreeRTOS heap (task stacks, queues) | `ucHeap` | 33,152 |
| RadioFoundry codec | `static_codec` | 7,896 |
| Vocoder | `state` | 7,168 |
| **M17Link** KISS TNC | `port` | 5,200 |
| **M17Link** messenger and apps | `app` (`m17l_apps_t`) | 5,024 |
| RadioFoundry storage | sector buffer | 4,096 |
| **M17Link** station view | `view` (`radio_view_t` copy in `m17link_rf.c`) | 604 (removed in 16.1D) |
| `.data` (all) | initialized data | 1,184 |

Language tables (flash): `lang_he_text` 33,978 B and `lang_en_text` 23,432 B. M17Link code totals about 123 KB of
flash, including about 58 KB of language tables. Details: [MEMORY_ANALYSIS.md](MEMORY_ANALYSIS.md).

## 6. Classification of findings

A = fixed in this phase. B = a risk that is documented and left unchanged. C = tried and rejected. D = needs an owner
decision.

| # | Finding | Class | Where |
|---|---|---|---|
| F1 | dmrrf 76 B free in integration (target 384 B) | A | overlay 0600 → 396 B |
| F2 | ui 416 B free (target 640 B) | A | overlay 0600 → 640 B |
| F3 | No runtime view of task stacks in M17Link's flat-key format, with validity, schema and counters | A | overlay 0601, `m17_stack` |
| F4 | `m17link_rf.c` kept its own 604 B `radio_view_t` copy that runs only on the host task | A | uses `hostlink_view` (−604 B RAM) |
| F5 | `m17l_csma_diag` record in `.data` (initializer only set the state to 0) | A | moved to `.bss` |
| F6 | The profile matrix lost the RAM figure when the linker printed it in KB | A | `tools/fwmatrix/profile_matrix.py`, regression test |
| F7 | The toolkit showed the static free figure as the expected runtime minimum; the checker's figure is net of its 128 B margin, so a task reading below static + 128 B went unnoticed | A | `fwval.py` predicts static + 128 B and reports WARN below it; regression tests |
| F8 | Infeasible tick-hook edge in the static graph | B | 12 B only; official figures kept ([STACK_ANALYSIS.md](STACK_ANALYSIS.md) 3.1) |
| F9 | Idle task 120 B free, the lowest after the change (upstream `configMINIMAL_STACK_SIZE`) | B | unchanged |
| F10 | Cross-task reads of the UI's `radio_view_t` copy from the host task (`m17link_view`, `m17link_status`) and from the receiver (`lq_rssi`); a torn read is possible | B | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) K16.1-3 |
| F11 | LTO | C | fails to link (newlib stubs) |
| F12 | Smaller Hebrew tables | C | the generator already drops untranslated, identical and unused keys |
| F13 | experimental ui 628 B (12 B short of 640 B) | D | [STACK_ANALYSIS.md](STACK_ANALYSIS.md) 4.3 |
| F14 | `m17-full-exp` (lab) leaves 2.4 KiB flash and 3.3 KiB RAM after the reserve | D | lab profile, unchanged |
| F15 | Persistent messages in external flash | D | Phase 18, [EXTERNAL_FLASH_AUDIT.md](EXTERNAL_FLASH_AUDIT.md) |
