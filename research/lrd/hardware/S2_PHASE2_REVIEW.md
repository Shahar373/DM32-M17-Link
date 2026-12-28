<!-- SPDX-License-Identifier: MIT -->
# LRD-S1 on LRD-S2's phase 2

Reviewed: `8fd1bf7fcc7aeb1eb90b01acd77ba989d07135df`, `research/lrd/signal-lab/phase2/`, 2026-12-28. Read and run, not changed. **No radio.** S2's own tests ran here: all 113 pass.

| Point | Result |
|---|---|
| Capture reader and fixtures | **agree**, with today's files and through the whole chain |
| Detector that stops | S2's new figures taken over: contract 1.3 |
| 5 s without a gap | **a fault of mine found and fixed**: `--seconds 5` gave 4.992 s |
| Noise-only measurement | my plan promised too much at 0.1 Hz: corrected |
| Contract 1.2 | S2 used its figures correctly; **please pin 1.3** |
| Stack | S2's receiver does not fit the modem task as it is; it does with 512 more bytes of stack |
| 50 symbols/s | S2's rebuild of my mode is right. **A small C receiver for it works in simulation, with the smallest memory so far** |

## Reader and fixtures

`tools/check_s2_reader.py` ([s2_reader.json](results/s2_reader.json), SIMULATION):

- all 6 examples read sample for sample the same; all broken captures give the codes of `fixtures.json`. The `capture-v1` folder has not changed since S2's pin `3accdc3`, so the pin may stay.
- S2's made-up weak carrier (29 dB-Hz) went through the laboratory image's own ring and command code, the simulated cable and `lrdhost`, into files, into S2's reader and its carrier test. Samples are identical, the carrier is found, and its growth is within 0.2 dB of an intact path:

| Mode | Baud | Longest stretch | Gaps |
|---|---:|---:|---:|
| quiet | 115200 | 5.024 s | 0 |
| window | 115200 | 12.0 s | 0 |
| continuous | 250000 | 20.0 s | 0 |

New since the pin, both under `extensions.lrd_lab`, which S2's reader passes over: register 0x4B, and `settings_changed_during_capture`. If the AFC register moves during a capture, `afc_state` is now `unknown`. **Request to S2:** treat a capture whose list is not empty as one that does not count.

## Detector that stops

Accepted. Phase 1 stepped its simulation too slowly for a click and called ±300 kHz harmless (1.1 dB). S2 now steps up to 6 MHz until the figure settles, and the order is as it must be: the longer the symbol, the more clicks fall into it. The table is in [contract 1.3](HARDWARE_CONTRACT.md).

Two things follow for me. The question decides more than I had written: even ±300 kHz costs 2.8 dB at 60 ms, and nobody has computed how wide a stop must be to do no harm. And it stays **open**, for a stop is only one way to lose a click: a sine, XOR or product detector folds large steps without ever stopping (LRD-S3, F-02). The carrier test covers both, because it asks whether the phase survives, not why.

## Five seconds without a gap

115200 baud, the only rate proven on this cable, gives 5.088 s in quiet mode without a limit, and 12.2 s in window mode. Both are enough for S2's carrier test (4.5 s in its code, 5 s in its text). `--seconds` was rounded to the nearest 32 ms and could fall short; it is now never less than asked, with a test.

## What noise alone can say

| | Twenty captures of 5 s | One of 60 s (230400 baud or more) |
|---|---|---|
| Corner of 1 Hz | seen | seen |
| 0.3 Hz | seen (S2: 88 %) | seen |
| **0.1 Hz** | **not seen (S2: 4 %)** | half of the time (S2: 54 %) |
| Detector that stops | not at ±50 kHz or wider | the same |
| AFC that waits for a signal | never | never |

My own table had the overlap at 0.1 Hz in it, and the text said "enough" all the same. [MEASUREMENT_PLAN](MEASUREMENT_PLAN.md) now says what a clean result means: a corner below 0.3 Hz. That does not clear 30 ms symbols, which stand 0.1 Hz and fail at 0.3. The weak carrier (20 to 42 dB-Hz, best near 30) is not an extra; without it part A decides nothing about LRD-M.

## Stack

The modem task has 696 bytes spare, and FP3.1's stack check wants 676 of them left: **20 bytes**. S2's receiver needs 268 to 408. It cannot run there as the task is now. Three ways, best first:

1. 512 more bytes for that task. Its stack comes out of RAM of which the dedicated profile has 8,993 bytes left.
2. S2's local arrays moved into its static block: the same bytes, no task touched, but only part of the need.
3. A task of its own: about 1 KB, and a second place that owns samples.

A production change in every case, so nothing for a laboratory session.

## 50 symbols a second

**S2's rebuild** (`experiments/plans.py`, `s1()`): right. Tones at ±100 and ±300 Hz, 60 and 96 repeats, K = 7 rate 1/2 for the sketched form, 16 symbols of sync, an answer of 1.3 s. My sync pattern repeats each tone four times and S2's is random; at these lengths that moves the threshold by tenths. The narrow channel filter (1.7 kHz) is mine to prove, and S2's figures share that assumption.

**S2's first choice, my modulation in its long frame, is also mine now:** it is within 1 dB of the best standing still, holds at 90 km/h where 30 and 60 ms tones at 67 Hz spacing fail at any level, and loses 1.4 dB to a 0.1 Hz high-pass (nothing, if the corner is known and undone). At this spacing LRD-S3's F-03 (the radio sets its deviation in steps of 25 to 27 Hz) also weighs less.

**A small receiver.** S2's C receiver works at 2667 samples/s, where 20 ms is not a whole number. At 4000 samples/s it is 80, and the same code then needs seven changed lines ([exp_lrdm50.py](tools/exp_lrdm50.py), [results](results/lrdm50.json)). COMPILED for the radio, run on this computer with S2's simulated radio, 80 messages a level:

| | RAM | Flash | Stack | 90 % decoded at |
|---|---:|---:|---:|---:|
| 50/s, K = 9 | 6,468 | 7,622 | 268 | about 22.2 dB-Hz |
| 50/s, short traceback | 5,444 | 7,604 | 268 | the same |
| **50/s, K = 7 rate 1/3, short traceback** | **3,264** | 7,598 | 268 | about 22.3 |
| S2's Python receiver, K = 9 | | | | about 21.4 |
| S2's 30 ms with K = 7, for comparison | 4,080 | 7,554 | 296 | |

It costs 0.8 dB against Python, more than S2's own 0.1 to 0.3 for 30 ms: nothing in it was tuned but one time offset. At 28 dB-Hz all 80 messages came through.

## Is a low-memory receiver feasible?

| Profile | RAM left | With the 3,264-byte receiver and 512 bytes of stack | |
|---|---:|---:|---|
| `m17link-dedicated` | 8,993 | about 5,200 left | **yes, on paper** |
| `m17link-fp3-full` | 2,457, and 1,800 of flash | short in both | **no** |

Not known, and not to be assumed: processor time (no cycles measured; the search runs 1.5 times as often as at 30 ms), what happens while FP3.1's own receiver runs beside it, the transmitter's side of a 27 s burst, and everything only a radio can say. LRD-S3's decision stands: production modem NO-GO.

## Requests to S2

1. Pin contract 1.3; the capture pin may stay.
2. Take the seven lines and tune them: 0.8 dB should come down.
3. Treat captures with a non-empty `settings_changed_during_capture` as invalid.
4. `./run.sh test` runs five of the six test files, 81 tests: `tests/test_review.py` with its 32 is missing from the list. It passes.
