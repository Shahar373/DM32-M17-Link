<!-- SPDX-License-Identifier: MIT -->
# Codec 2 1600 on the radio: performance audit (Session 2)

Scope: why the 1600 decode missed its target in the operator's C1a run, what is known, what is not, and what the
firmware now measures. Labels: BUILD_VERIFIED, HOST_VERIFIED, HARDWARE_VERIFIED (none in this file is hardware
verified unless it quotes the operator's reading).

## 1. Budget

| Item | Value | Source |
|---|---|---|
| Frame | 40 ms = two 20 ms halves (one 1600 frame of 8 bytes per half, voice+data) | M17 spec, `radio_m17.c` |
| Deadline per half | 20 ms | the audio block period |
| Target per half | 16 ms (20 ms less the 20 % margin agreed for C1a) | RXTX_OPERATOR_TEST_PLAN.md, `c1a_report.py --margin-pct` |
| Counter | `hal_cycles`, assumed 84 MHz (CPU 168 MHz / 2). Wraps after about 51 s | platform; **not measured on the radio until now** (`c16.cyc_ms`) |

## 2. What the radio reported (HARDWARE, operator reading, before Session 2)

| Reading | Value | At 84 MHz |
|---|---|---|
| `c2.c1600_dec_crc` | `0xdf13a4ab` (matches the host) | bit-exact decode on the radio |
| Peak, run 1 | 2,019,202 ticks | 24.0 ms: over the 20 ms deadline |
| Peak, run 2 | 1,543,421 ticks | 18.4 ms: over the 16 ms target |
| Mean | about 1.21 M ticks | about 14.4 ms |

Only two runs exist, and the conversion to ms rests on the unmeasured 84 MHz assumption. No cause was established
(PHASE8.md).

## 3. Where the decode's work goes (HOST_VERIFIED, instruction counts)

Host profile of the same decoder (`research/codec2/bench`, `golden.sh --radio-dsp`, the radio's DSP options):

| Stage | Share of decode instructions |
|---|---|
| Real FFTs (`mbe_rfft`, `mbe_irfft`, `cfft`) | about 46 % |
| Spectral envelope (LSP to amplitudes) | about 38 % |
| Dequantization, unpacking, the rest | about 16 % |

Instruction share is not time share on the radio: the CK803S executes from XIP flash at 0x03000000 through a cache,
and its misses do not show on the host. The radio's 3200 bench already reports `c2.rfft_cycles` and `c2.rfft_calls`;
the operator's 3200 reading put one real FFT at roughly 68 k ticks. Stage times for one 1600 frame on the radio are
in `c2.dq40`, `c2.env40`, `c2.syn40` (diagnostic profile only).

## 4. Why a peak can be far above the mean: hypotheses

| # | Hypothesis | Evidence for | Evidence against | Status |
|---|---|---|---|---|
| H1 | **Preemption.** The `dmr` soft-modem task runs at priority 5, the same as `audio`, with time slicing on. A half that is sliced loses whole ticks (1 ms) to `dmr`; the `dmrrf` task (6) and the timer task (6) preempt both | Priorities read from the source (RTOS_TIMING_AUDIT.md); the measured half is wall time from `hal_cycles`, so any other task's run is counted in it | None yet | HYPOTHESIS: `c16.own_*`, `c16.stolen_*`, `c16.steal_by` now measure it |
| H2 | **Flash cache misses.** The FFT and envelope code run from XIP flash; a cold or thrashed cache costs more than the host predicts | The first half after init is the most expensive in many cache-based systems | The 3200 decode uses the same FFT and did not show such peaks | HYPOTHESIS: image `m17link-c1a-ramfft` moves the FFT to RAM for an A/B |
| H3 | **Interrupts.** ISR load measured on the radio earlier at about 2.7 % | Small on average | Too small to explain a 10 ms excess unless bursty | HYPOTHESIS: included in `c16.own_*` (interrupts are not subtracted); a large own time with low steal points at H2 or H3 |
| H4 | **The counter is not 84 MHz.** Every ms value above assumes it | Never checked | The 3200 numbers looked plausible | HYPOTHESIS: `c16.cyc_ms` measures ticks per ms against `hal_micros` |
| H5 | The decode itself is too slow on this CPU | The mean (14.4 ms) leaves little margin | The mean is under the target | Decided by `c16.own_max` in both A and B |

## 5. What the firmware now measures (overlay 0100, BUILD_VERIFIED + HOST_VERIFIED)

The gate is unchanged: `c2.c1600_dec_cycles` (scheduled peak), `c2.c1600_dec_mean`, `c2.c1600_dec_crc`, measured
over the same 40 scheduled halves as before. The scheduler-held replay (`c1600_ns0/ns1`) is kept for comparison
only. New, in debug link view section `m17_c16` (47), only with `CONFIG_TASK_CPU` (the `m17link-c1a` profiles):

| Key | What |
|---|---|
| `c16.cyc_ms` | ticks per ms, measured over the whole bench against `hal_micros` (H4) |
| `c16.cold` | the first half after decoder init |
| `c16.h0_max`, `c16.h1_max` | warm maxima of first and second halves of a frame |
| `c16.p50`, `c16.p90`, `c16.p95` | percentiles over the 40 halves (nearest rank) |
| `c16.own_max`, `c16.own_mean` | each half less the time other tasks ran in its place (H1 removed; ISRs remain) |
| `c16.stolen_max`, `c16.stolen_sum`, `c16.preempted`, `c16.switches` | how much other tasks took, in how many halves |
| `c16.steal_longest`, `c16.steal_slice`, `c16.steal_by` | the longest absence, its longest single run, and that task's name |
| `c16.over16`, `c16.over20`, `c16.own_over16`, `c16.miss_run`, `c16.hist` | deadline counts, longest run of consecutive misses, 2 ms histogram |

The steal accounting uses FreeRTOS's `traceTASK_SWITCHED_OUT/IN` hooks (compiled only with `CONFIG_TASK_CPU`) and
only counts while a half is being measured. A re-pick of the same task without another running between is not
counted as a steal. Overhead: a few dozen instructions per context switch in the diagnostic image only; the daily
image does not contain the hooks.

The bench's view reply was too long once the 1600 keys were added to `m17_cal` (about 1,253 of 1,002 bytes): the last
block was silently cut. The 1600 keys now live in `m17_c16` (at most 683 bytes, host test), `m17_cal` is back to at
most 998 bytes, and the debug client reports `truncated=1` and names missing keys instead of failing with a
KeyError.

## 6. Interpretation table

In [NEXT_HARDWARE_TEST.md](NEXT_HARDWARE_TEST.md), section 5. In short: own time under target with a large steal
means scheduling (no codec change); own time falling clearly with the FFT in RAM means flash; own time over target in
both images means the decode needs less work.
