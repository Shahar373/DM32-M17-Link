# Resource and concurrency audit (Phase 7)

**Everything here is static analysis of the built image, or a host test. Nothing was measured on a DM-32UV.** The
runtime counters listed in §5 are what the operator reads on the radio (C1a–C4 in
[RXTX_OPERATOR_TEST_PLAN.md](../release/RXTX_OPERATOR_TEST_PLAN.md)). The C1a report tool turns them into a
pass/fail page.

The images were built from this commit's sources with RadioFoundry's own toolchain, linker map and
`make stack-check` (tools/stack_check.py: a static worst-case call graph per FreeRTOS task, plus the RTOS overhead
and a 128 B margin that must stay free).

## 1. Memory

| | m17link-daily | m17link-experimental | Phase 7 start (P7-1) |
|---|---|---|---|
| Flash | 659,576 B of 880 KB (73.20 %) | 659,580 B | 659,176 B |
| RAM (static) | 181,616 B of 211,456 B (85.89 %), 29,840 B free | 181,616 B | 181,576 B |
| sha256 at commit `cfffec6` (Phase 7 tested commit) | `ae0c52840217ab072335f872d17a5d6ea56ec6d1d1fbb2119d5f36b14c79dcf3` | `010e4c4777deb308bacc88302f2545d640024dddced3aa2158a227152b31e1c1` | — |

The two images differ only in the Band Scope's power-on default. The SHA-256 belongs to a commit: the build stamps
the commit's time (`RFOUNDRY_GIT_TIME`), so the same sources at another commit give another hash with the same
size.

What Phase 7 added to the image:

- 420 B of flash: the queue high-water marks, per-task stack rows and the health parts;
- 40 B of RAM: the static key buffer for the per-task rows, kept off the UI stack.

The log store, the area guard and the RadioFoundry storage adapter are **not in the image**: nothing calls them, and
the adapter compiles to nothing without `CONFIG_M17LINK_PERSIST`.

### Biggest static RAM users (daily, from the map)

| Symbol / module | Bytes | What |
|---|---|---|
| `ucHeap` (`.rtos_heap`) | 33,152 | FreeRTOS heap: task stacks and queues |
| `fb_words` (core/ui) | 34,100 | display frame buffer |
| `static_codec` | 7,896 | Codec 2 workspace (static, no heap) |
| `state` | 7,168 | DMR/modem state |
| `app` (m17link_apps) | 5,496 | messenger, link tester, scope, VD TX queue (4 × 112 B), slot ring (16), packet ring (2 × 128 B) |
| `port` (core/m17link) | 5,156 | KISS host port with its 2 KB ring |
| `spk_q` | 1,280 | speaker audio queue |

The module totals are in `firmware/scripts/resource_audit.py MAP` (core/ui 50,813 B, platform 52,171 B, m17link_apps
5,871 B, core/m17link 6,905 B).

## 2. Stacks (static worst case, both images identical)

| Task | Stack | Deepest | Free | P7-1 | Deepest path now |
|---|---|---|---|---|---|
| audio | 6,144 | 4,328 | **1,620** | 1,620 | AMBE/codec decode (`@hrc_codec` 4,096) |
| radio | 3,104 | 2,228 | 680 | 680 | radio task |
| host | 3,008 | 1,844 | **968** | 880 | host link |
| ui | 2,064 | 1,440 | **428** | 412 | RadioFoundry's dual home screen (`ui_draw_home_dual` → `gfx_text`) |
| dmr (M17 receive / provider) | 2,048 | 1,144 | 708 | — | soft modem → `m17_stream_decode` |
| start | 2,560 | 1,724 | 640 | — | |
| input | 1,024 | 432 | 396 | — | |
| dmrrf | 1,024 | 376 | 452 | — | |
| gps | 1,536 | 352 | 988 | — | |
| timer | 1,024 | 296 | 532 | — | |
| idle | 576 | 260 | 120 | 120 | (the least free; RadioFoundry's setting) |
| irq (own stack) | 2,048 | 424 | 1,496 | — | tick handler, one handler at a time |

**The ≈412 B UI margin.** Adding per-task stack rows first cost 12 B, and then 28 B when the rows moved to a
function of their own: the health screen was the UI task's deepest path. `m17l_rf_health` itself had a 228-byte
frame (the host status, the codec counters and a text buffer, all at once) and called `kvf` → `snprintf` (532 B).
It is now split into four parts that are not inlined (`health_radio`, `health_host`, `health_codec`,
`health_stacks`), so those locals are never on the stack together. Results:

- UI: 412 → **428 B** free. The health screen is no longer the deepest UI path.
- Host: 880 → **968 B** free. The debug link reads the same health view.

No safety margin was reduced, and no stack size was changed.

## 3. Real-time paths and deadlines

| Path | Task (priority of 0–6) | Work | Bound |
|---|---|---|---|
| 1600 decode / encode | audio (5) | one 20 ms half per call | **not measured on the radio.** Estimate from ARM instruction counts: ≈ 16.5 ms peak per 20 ms half (82 %), ≈ 25.7 ms average per 40 ms frame ([CODEC2_NATIVE_RESEARCH.md](CODEC2_NATIVE_RESEARCH.md) §10). This is not C-SKY timing; C1a measures it |
| VD data half into a TX frame | audio callback | `m17l_apps_tx_data`: 8 bytes from the VD queue, O(1), no lock, never waits | host: 0.6–5.5 µs max per call in the E2E test (host CPU, not the radio) |
| Received data half / packet | dmr (5) | `m17l_apps_rx_slot` / `_rx_packet`: bounded copy into a ring, drop and count when full | 8 B / ≤ 128 B copy |
| Messenger, link tester, scope | ui (1) | drains the rings, encodes, queues | not real time; lowest application priority |
| KISS host link (network) | host (3) | KISS framing, PPP/IP, debug link | below audio (5) and the receiver (5) |

**Voice is never blocked by data or network.**

- The audio callback takes data only if a message is already queued, and otherwise sends zeros.
- A full VD queue refuses at the producer (the UI task), and the message becomes FAILED at once.
- The receiver only copies into rings, and a full ring drops and counts the frame.
- The host link runs at priority 3, under the audio and receiver tasks (5).

The E2E test checks this at the protocol level: voice bits are identical with and without data
([E2E_VOICE_DATA.md](E2E_VOICE_DATA.md)). On the radio, C4 checks it: KISS traffic during 1600 receive, with
`late`, the under/overruns and the watchdog gap read before and after.

## 4. Shared data and ownership

| Shared object | Producer → consumer | Mechanism | Verdict |
|---|---|---|---|
| slot ring (16) | dmr task → ui task | single producer / single consumer; `volatile` uint8 head/tail; compiler barrier between the data and the index on both sides | correct on this single-core CPU; overflow counted |
| packet ring (2) | dmr task → ui task | same | same |
| VD TX queue (4) | ui task → audio callback | same (`m17l_vd_tx_push` / `m17l_vd_tx_slot`); only the consumer touches `off` / `seq` / `sent_copies`, and `m17l_vd_tx_restart` is called only from the consumer | correct |
| `started` flag | ui → dmr, audio | `volatile`. The hooks are registered after `started = true`; the init is an external call (a compiler barrier, no LTO) | correct |
| health stack snapshot `ts[]` | ui and host tasks | **was:** `if (!busy) busy = true` (two separate steps). If one task was preempted between them, both could fill `ts[]` and report torn values. **Now:** the check and the set run inside `taskENTER_CRITICAL` | **race fixed** in this phase |
| messenger and app state | ui task (owner); host task reads the view | the host reads counters and lists for the debug link: aligned 32-bit reads, possibly one tick stale, never written | acceptable (a report can be a tick stale) |
| `ui_view()` radio view | ui task's copy; read by the host task for health | documented as a snapshot that may be a tick stale | acceptable |
| RadioFoundry flash | settings, codeplug, CPS | `storage_lock()`; the M17Link store adapter takes the same lock | adapter disabled |

Fixed buffers only, with no heap use in the M17Link application code. Every queue is bounded and counts its drops.

## 5. Runtime instrumentation (what the radio reports)

| Value | Key (debug link `m17link`/health view, Studio Health) | New in Phase 7 |
|---|---|---|
| Codec 1600 decode/encode time, avg and peak (µs) | `health.codec_{dec,enc}_us_{avg,peak}` | |
| Deadline misses | `health.deadline_misses` (`m17link.c1600_late`) | |
| Audio under/overruns | `health.audio_underruns`, `health.audio_overruns` | |
| Least stack free, any task | `health.stack_min_free` | |
| **Stack free per task** (high-water mark) | `health.stack_free.<task>` | yes |
| Heap, least free | `health.heap_min_free` | |
| Watchdog, longest gap | `health.watchdog_max_gap_ms` | |
| KISS ring drops | `health.ring_drops` | |
| **Slot ring / packet ring high-water mark** | `apps.slot_ring_hwm` (of 16), `apps.pkt_ring_hwm` (of 2) | yes |
| **VD TX queue high-water mark** | `apps.vd_txq_hwm` (of 4) | yes |
| Ring drops (apps) | `apps.slots_dropped`, `apps.pkts_dropped` | |
| Codec bench, no RF (C1a) | `c2.c1600_dec_cycles`, `_mean`, `_crc`, `c2.c1600_enc_*`, `c2.audio_free` | |

The unit test exercises the high-water marks: the slot ring reached 16 of 16 when overrun, the packet ring 1 of 2,
and the VD TX queue 1 of 4.

**Operator report:** `tools/diagnostics/c1a_report.py` reads the saved values (key=value text, JSON/JSONL or the
Health CSV) and writes a Markdown page with PASS / FAIL / INCOMPLETE and the image's SHA-256. It converts cycles at
84 MHz (RadioFoundry's `hal_cycles`, half the 168 MHz CPU clock) and says so. The tool measures nothing. A report
from it is a hardware result only if the values it reads came from the radio.

## 6. Open items (hardware)

- The C1a codec time on the C-SKY CPU, and everything in §3 marked "not measured".
- The runtime stack high-water marks against the static worst case, especially the UI task's 428 B and the idle
  task's 120 B.
- Heap least free (`ucHeap` 33,152 B; the plan wants more than 2,048 B free).
- Watchdog gaps during KISS traffic plus 1600 receive (C4).
