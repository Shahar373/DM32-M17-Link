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
