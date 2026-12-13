<!-- SPDX-License-Identifier: MIT -->
# RTOS timing audit (Session 2)

Source: RadioFoundry tree `56417e3e` with this repo's overlays, DM32 (`hrc7000` platform). Static reading of the code;
nothing here is measured on the radio.

## 1. Scheduler

`configUSE_PREEMPTION 1`, `configTICK_RATE_HZ 1000`, `configMAX_PRIORITIES 7`, time slicing at its FreeRTOS default
(on): ready tasks of equal priority share the CPU in 1 ms ticks. The C-SKY port does not save HI/LO on a context
switch; the link checks (`csky_hilo_check`) that no task code uses them.

## 2. Tasks (DM32 build)

| Task | Priority | Stack (words) | Notes |
|---|---|---|---|
| `dmrrf` (DMR RF bursts) | 6 | 256 | above the glue's DMR task: burst timing first |
| timer service | 6 | | FreeRTOS timers |
| `audio` | 5 | 1536 | 20 ms blocks; the vocoders (3200 and 1600) run in its callback |
| `dmr` (soft modem / DMR glue) | **5** (`configMAX_PRIORITIES - 2`) | 512 | **same priority as `audio`** |
| `start` | 5 | 640 | startup only |
| `radio` | 4 | 776 | radio state machine, M17 engine requests |
| `input`, `host` (host link, KISS TNC) | 3 | 256, 752 | |
| `ui` | 1 (`tskIDLE_PRIORITY + 1`) | 516 | |
| `gps` | 1 | 384 | |
| idle | 0 | | |

## 3. Findings

| # | Finding | Kind | Consequence |
|---|---|---|---|
| R1 | `audio` and `dmr` share priority 5 with time slicing on. While both are ready, a 1600 decode half can be interrupted at each tick for a whole slice | CONFIRMED by code reading (the `dmr` task is created once at DMR glue init and stays). Whether it is ready often while an M17 channel is selected is NOT known | Can explain peaks well above the mean (H1). Not yet measured |
| R2 | `dmrrf` and the timer task (6) preempt `audio` at any time | CONFIRMED by code reading | Expected and short; measured by `c16.steal_*` |
| R3 | The C1a gate measured wall time between two `hal_cycles` reads, so R1/R2 time was counted as decode time | CONFIRMED | The gate is kept as is (it is what the deadline sees); `c16.own_*` adds the decode-only view |
| R4 | No code in the audio path masks interrupts or holds the scheduler for the decode. The bench's held replay (`ns0/ns1`) suspends the scheduler only for one comparison frame | CONFIRMED | No change; the watchdog is untouched |
| R5 | The KISS host stream could be reopened while the previous one was still draining (the radio's ring was reset under the engine) | CONFIRMED by code reading, FIXED (TNC refuses with code 7, binding checks `radio_m17_host_stream_busy()`) | Prevented a cut-off tail; see FIRMWARE_API_PROPOSAL.md |

## 4. What was not changed, and why

No priority was changed. Moving `dmr` below `audio` could delay DMR bursts (its callback drives the soft modem), and
raising `audio` above `dmrrf` would put burst timing at risk. The decision waits for `c16.steal_by` on the radio:

| Radio shows | Option | Risk |
|---|---|---|
| `steal_by=dmr`, own time under target | Give `audio` priority 6 only while a 1600 half decodes, or `dmr` 4 when no DMR call is active | DMR timing; needs DMR RX/TX regression (T-series) |
| `steal_by=dmrrf` or timer | Short and expected: accept, or shorten the work in those tasks | low |
| no steal, own time over target | not a scheduling problem | none here |

## 5. Instrumentation cost

`traceTASK_SWITCHED_OUT/IN` call `task_cpu_switched_out/in`, only in builds with `CONFIG_TASK_CPU` (diagnostic
profiles). Each call compares the task with the watched one and, while a half is measured, reads `hal_cycles` once.
Release profiles (`m17link-daily`, `daily-rx-only`) are built without it. Host test `taskCpuTest` covers steal
accounting across a counter wrap.

## 6. Watchdog, under/overruns, queues

Not changed. Readings to collect on the radio: `watchdog` view (`max_gap_ms`, resets), `m17` view (under/overruns),
`tasks` view (stack free per task, heap minimum). Stack margins from the static stack check are in
FIRMWARE_MEMORY_AUDIT.md.

## 7. The `dmr` task on an M17 channel (cycle 2, decision 1)

Source read: `platform/hrc7000/dmr_glue.c` (`dmr_task`), `hrc7000_air.c`, `core/m17/m17_air.c`, `m17_rx.c`.
STATIC_ANALYSIS only; no hardware timing yet.

| Question | Finding |
|---|---|
| What it runs during M17 | `ulTaskNotifyTake(…, 10 ms)` then, with the air session on, `hrc7000_air_poll`: copy the sample half the ISR filled, then the M17 soft modem on it (`air_softmodem_rx`: sync search, demodulation, `m17_stream_decode` with the Viterbi decoder, LICH Golay, packet CRC) and the receiver's callbacks (the 1600 voice/data frame handed to the audio path, the host and link-quality taps) |
| Essential M17 work? | Yes. It **is** the M17 receiver: on this radio M17 is demodulated in software in this task. The DMR engine's work (`hrc7000_dmr_poll`, the event pops) is skipped while the air session is on (`continue`) |
| Avoidable polling | The 10 ms timeout wakes the task when no half arrived (≤ 100 wakeups/s, each a few µs: a notify check and `hrc7000_air_poll` finding nothing). Halves arrive every 32 ms (256 samples at 8 kHz), so about two of three wakeups are empty. Cost per empty wakeup is small but not measured |
| Redundant processing | None found: the stream decode runs once per frame and is shared by voice and the taps (`m17link_tap_wanted`; cycle 2 keeps it so: the link-quality tap adds a call, not a decode) |
| Blocking | None in the receive path; the ring is 512 samples (64 ms), so the task may be late by up to one half without loss (`air.rx_dropped` counts losses) |
| Shared responsibilities | DMR and M17 share the task and the modem's ISRs; on an M17 channel only the air path runs |
| Jitter source for audio | `dmr` and `audio` both have priority 5 with time slicing on: a half's demodulation that overlaps an audio half takes turns with the decoder at each 1 ms tick. This is the preemption hypothesis C1a's `c16.steal_by` is built to confirm or reject |

Decision (as instructed): **no priority or scheduling change in daily** until the hardware names the task that takes
the time. Measurements that will decide it: `tasks cpu` (the `dmr` share on an idle M17 channel and while receiving),
`c16.steal_by`/`c16.steal_max` in the benches, `air.rx_dropped` in the m17link/air views.

Prepared alternatives, in the order to try **only if** `steal_by` names `dmr`:

1. Diagnostic image C: `m17link-c1a` with `configUSE_TIME_SLICING 0` (equal-priority tasks then run to their block
   point instead of alternating each tick). One line in the FreeRTOS config, no code change; risk: a task that never
   blocks starves its peers, so it stays a measurement image. Not built yet: no evidence asks for it.
2. Drop the 10 ms poll timeout to the half period (or wake only on the ISR's notify) while the air session is on: fewer
   empty wakeups. Needs the ISR notify path checked for every half, including overruns.
3. Priorities: `dmr` above `audio` would make the decode the one preempted (it has a 20 ms deadline per half, the
   modem has 64 ms of ring), so the likely order is the opposite: only with measurements of both.

Not proposed: moving work out of the receiver (it is the radio's only M17 demodulator), or masking interrupts.
