<!-- SPDX-License-Identifier: MIT -->
# Structural RAM investigation (Phase 15A, section 9)

All sizes are from the map file of B00 (`m17link-integration`, measurement identity), read by `tools/memory/analyze_firmware.py`, unless marked otherwise. **Result: none of the structural changes below was adopted.** Each one either saved nothing when measured, or needs a proof of mutual exclusion or a hardware test that this session cannot do. The profile savings in [BUILD_MATRIX.md](BUILD_MATRIX.md) come only from feature switches.

Labels: **MEASURED** (built and measured), **ANALYZED** (read from the map and source, not built), **ESTIMATED**.

## 9.1 Static buffers

The largest RAM objects in B00:

| Object | Bytes | Owner | Finding |
|---|---|---|---|
| `fb_words` (`core/ui/gfx.o`) | 34,100 | UI frame buffer, 4 bits per pixel, palette | Needed: the whole frame is kept for row hashing and partial updates. A band-wise renderer could cut it by about 30 KB, but every screen would have to redraw per band. That is a UI architecture change with CPU cost. Not in scope (Session 1, upstream) |
| `ucHeap` (`.rtos_heap`) | 33,152 | FreeRTOS heap_4 | see 9.6 |
| `static_codec` (`core/radio/radio_m17.o`) | 7,896 | Codec 2 3200/1600 state | Codec 2 1600 RX+TX needs 7,816 B, more than the 7,168 B AMBE lend block (`CODEC2_NATIVE_RESEARCH.md` §7). Sharing it needs a codec redesign and hardware tests C1-C6 |
| `state` (`platform/hrc7000/vocoder.o`) | 7,168 | AMBE vocoder state (the lend pool) | used by DMR voice; already lent to M17 for scratch |
| `app` (`m17link_apps/m17l_rf_glue.o`) | 5,508 (5,016 lean) | `m17l_apps_t`: messenger store, link test, health, scope | the messenger store is the user's message history, so it is not scratch |
| `port` (`core/m17link/m17link_rf.o`) | 5,200 | `m17l_port_t`: KISS and voice data rings | throughput buffers sized in Phase 8 (THROUGHPUT.md) |
| `sm` (`core/radio/radio_task.o`, `.ram_lo`) | 3,524 | radio state machine | |
| `conns` (`core/net/tcp.o`, `.ram_lo`) | 3,444 | TCP, 3 connections | **MEASURED**: `TCP_CONNS=2` −1,576 B, `=1` −3,152 B (B13, B13a). Lean-net uses 2 |
| `txBursts` (`core/dmr/dmrDataService.o`) | 2,726 | DMR data TX bursts | sized for SMS/IP; see [DMR_DEPENDENCIES.md](DMR_DEPENDENCIES.md) §4 |
| `dmrDataRxPacket` (`core/dmr/dmrData.o`) | 2,160 | DMR data RX | same |
| `up` (`core/hostlink/hostlink_net.o`) | 1,896 | PPP framing | gone in lean (MEASURED) |
| `buf`, `hc` (`core/net/http.o`) | 1,536 + 1,080 | HTTP server | gone in lean (MEASURED) |
| `ring` (`core/debuglink/dlog.o`) | 2,048 | DebugLink log ring | DebugLink is a preserved connectivity feature |
| `ring` (`core/dmr/dmrAirQueue.o`) | 2,048 | DMR air queue (`CONFIG_DMR_AIR_QUEUE_BYTES`) for data to air from the IP gateway | **MEASURED**: gone in lean (no IP gateway); kept in lean-net |

### Duplicate copies

| Copies | Bytes each | Total | Finding |
|---|---|---|---|
| `radio_view_t`: `shared_view` (radio_task), `view` (ui), `mixed` (ui_dual), `ui_svc_view` (ui_svc_storage), `hostlink_view`, `view` (m17link_rf) | 628 (604 in lean) | 3,768 | **ANALYZED, rejected.** Each copy is a snapshot owned by one task, taken under `view_lock`. The UI keeps `&view` across a tick while `ui_svc` refreshes its own copy. Sharing would put a lock or a race on every draw. The duplication is the lock-free design |
| `settings_t`: `live`, `saved`, `before` (`core/settings/settings.o`) | 412 | 1,236 | **ANALYZED, rejected.** `saved` detects changes for the 2 s write-behind and `before` gives rollback. All three are needed by the store's atomic save |
| `settings[UI_SET_RAM_COUNT]` (`core/ui/ui_svc_stub.o`, `.data`) | 344 | 344 | **ANALYZED, candidate.** Mutable `int32_t` defaults. As `int16_t`, it would save 172 B of RAM and 172 B of flash if every value fits. The API takes `int32_t`, so this needs a range check in `ui_svc_ram_set`. RadioFoundry code: upstream request U3 |

### Buffers of disabled features

**MEASURED, 0 B.** An experimental overlay gave every `RFOUNDRY_CPU_RAM`/`RFOUNDRY_COLD_RAM` variable its own input section, so `--gc-sections` could drop unreferenced ones. Lean linked exactly the same RAM. Every DMR data buffer is still referenced by emergency, crash report or SMS code in `dmrDataService.c` that is not guarded by `CONFIG_DMR_SMS`. The overlay was reverted. The baseline SHA was checked unchanged afterwards.

## 9.2 Structure layout

- RAM padding found by the analyzer between input sections: **522 B** in B00 (`ram_padding`). Flash padding: 1,686 B. These are alignment gaps between objects, mostly 4-byte alignment of `.bss` symbols after byte arrays. Reordering is the linker's job (`--sort-section=alignment` would change every image's layout and SHA).
- Internal padding of the M17Link structures, **MEASURED on the target ABI**. The C-SKY compiler was run with `-Wpadded`, and `sizeof` was read back through `csky-elf-nm` from a probe object. `uint64_t` aligns to 4 on CK803S.

  | Structure | sizeof | Padding found | Reordered | Saving |
  |---|---|---|---|---|
  | `m17l_msg_t` (20 per messenger: 12 inbox + 8 sent) | 112 | 2 B before `peer`, 3 B at the end | 108 (`local, at_ms, tok, peer, wire_id, state, via, flags, code, text`) | 4 B × 20 = **80 B** |
  | `m17l_msgr_t` | 3,332 | several 1-3 B holes after byte counters (`n_inbox`, `n_sent`, `quick_gen`, `vq_tail`) | not measured | under 16 B |
  | `m17l_apps_t` | 5,016 (this probe's configuration) | 1-3 B tails on its small structs | not measured | under 16 B |
  | `m17l_qsync_t` | 236 | 1 B before `len` | none | 0 |

  The `m17l_msg_t` reorder is a **candidate**. The messenger's RAM image (magic "M17M") is serialized field by field, so it keeps its format. Session 1/2 owns the messenger code and has to apply it ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) S1-3), with the messenger tests as the gate.
- Not done: packing. C-SKY CK803S traps or slows on unaligned word access. The messenger image (magic "M17M") and the quick-reply record are wire and storage formats, so they keep their layout.

## 9.3 Shared memory between exclusive modes

| Pair | Mutually exclusive? | Evidence | Decision |
|---|---|---|---|
| M17 `static_codec` and AMBE `state` | **Partly.** M17 and DMR voice are not simultaneous on one VFO, but dual watch can listen to both. The AMBE state must survive an M17 call when DMR is the other watch | `radio_lend.h` lend protocol; dual watch | rejected without a codec redesign and hardware tests |
| PPP `up` and KISS rings in `port` | **Yes at the protocol level.** The host link runs one protocol at a time, chosen by the first byte | HOSTLINK_MODES.md | rejected: the KISS rings also carry radio-side data (voice frames to the host) while the protocol switches; ownership is split between the host and audio tasks, and recovery after a cancelled switch is not specified |
| HTTP `buf`/`hc` and DebugLink `reply` | No. The HTTP server answers `/api/view` by calling the DebugLink view code | `core/net/http.c:590-600` | rejected |
| TX bursts and RX packet (DMR data) | No. Data RX can arrive during a TX retry window | | rejected |

Each rejection is because ownership, ISR access or recovery after cancellation could not be proven from the source. The brief forbids sharing "because two functions usually do not run at the same time".

## 9.4 Read-only data

`.data` is only **1,260 B** in B00:

| Object | Bytes | Const? |
|---|---|---|
| `__global_locale` (newlib) | 364 | no, libc |
| `settings` (`ui_svc_stub.o`) | 344 | no, written by `ui_svc_ram_set` |
| `w` (`core/net/webctl.o`) | 196 | no, state; gone in both lean profiles |
| `_impure_data` (newlib) | 80 | no |
| others | under 40 each | state words |

No writable initialized table can become `const`. Moving `.data` to `.bss` would not save RAM: both live in RAM. The flash copy of `.data` is 1,260 B. So the earlier qsync change (`.data` to `.bss`, commented in `m17l_rf_glue.c:312`) saved flash only, as the brief says.

## 9.5 Quick-reply synchronization (qsync)

| Object | Bytes | Owner | Role |
|---|---|---|---|
| `qsync` (`m17l_qsync_t`) | 236 (628 with msg-long) | shared by the host and UI tasks, under a short critical section | state, `set_seq`, `set_status`, `snap_gen`, and a record buffer used both as the GET snapshot and as the staged SET record |
| `qsync_out` | 220 | host task only | GET answer: 4-byte header and the record, copied out so the KISS framer can send it after the critical section ends |

Options:

1. **Drop `qsync_out` and write the GET answer straight into the KISS TX frame.** Saves 220 B. It needs a change to the KISS TNC's `QR_GET` handler: `m17l_rf_quick_get` would take a destination buffer instead of returning a pointer. Atomicity is unchanged, because the copy already happens outside the critical section from a consistent snapshot. Readback, stable IDs and generation counters are not touched. **Candidate, Session 2 owns the TNC handler** ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) S2-1). No HAL change needed.
2. Put `qsync_out` on the host task's stack. Rejected: it moves 220 B onto a stack with 904 B static margin, against the brief's rule.
3. Merge the snapshot and the staged SET record. Rejected: a SET arriving while a GET answer is in flight would corrupt the answer.

## 9.6 Dynamic allocations (FreeRTOS heap)

**Verified value:** `configTOTAL_HEAP_SIZE = 32*1024 + 384 = 33,152 B` (`boards/dm32/freertos_board.h:15`, which overrides the platform's 40 KB), heap_4, section `.rtos_heap`.

| Allocation | When | Size (ANALYZED) | Lifetime |
|---|---|---|---|
| Task stacks: start 2,560, host 3,008, input 1,024, radio 3,104, ui 2,064, audio 6,144, dmr 2,048, dmrrf 1,024, gps 1,536, timer 1,024, idle 576 | start-up | 24,112 + TCBs about 1,100 | forever (except `start`, which may end) |
| Queues: input events, radio requests, timer queue (8) | start-up | about 600 | forever |
| Mutexes and semaphores (storage ×2, radio view, satellite, ADC, UART, link UART, flash, SCT ×2, LCD bus) | start-up / first use | about 80 each, about 900 | forever |
| FM RX audio ring (`fm_rx_audio.c:45`) | each FM RX start, freed at stop | `RING_HALVES 4 × HRC7000_FM_RX_SAMPLES × 2`, about 2 KB | per FM session: **the only repeated alloc/free** |
| DMR soft hold (`dmr_glue.c:257`) | lazily, in DMR | small | per call |
| DebugLink air RX (`debuglink_air.c:316`) | DebugLink air tap only | `rx_mem_t` | while tapped |
| Zone share record (`ui_svc_zone.c:58`) | zone share only (off in M17Link) | | |

Peak at steady state is about 26.5 KB of fixed allocations plus 2 KB for the FM ring. The one physical reading (heap free 6,776 B) is consistent with that. The heap_4 coalescing allocator and a single repeated block of the same size keep fragmentation low.

The lean profiles do not change the heap. `HOSTLINK_TASK_STACK` follows DebugLink, not networking. **The heap is not reduced.** One physical measurement is not enough (brief 9.6).

**Hardware measurement plan (for the operator, read-only):**

1. Flash `m17link-lean` (or integration) with runtime TX inhibit on.
2. Read `view --section tasks` over DebugLink at: boot; after 10 min idle; after each of FM RX, DMR RX, M17 RX, M17 1600 TX into a dummy load, broadcast FM and airband; after 100 KISS messages; after 20 protocol switches KISS ↔ DebugLink ↔ CPS.
3. Record `heap_free` and `heap_min_free` (the high-water mark), and each task's stack high-water mark.
4. Repeat on two power cycles. Reduce the heap only if `heap_min_free` stays above 4 KB plus the largest lazy allocation in every run.

## 9.7 RTOS stacks

See [STACK_REPORT.md](STACK_REPORT.md). No stack was changed, no margin removed, no priority changed. The least static headroom, after the checker's 128 B margin, is the `dmrrf` task: 76 B in integration and 116 B in both lean profiles. The lean profiles drop the privacy path from its deepest chain.
