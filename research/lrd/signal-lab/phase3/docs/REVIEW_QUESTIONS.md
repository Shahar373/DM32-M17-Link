<!-- SPDX-License-Identifier: MIT -->
# Before the integration review: seven questions

**SIMULATION, BUILD and COUNTED instructions. Nothing here was measured on a radio.** Levels are C/N0 in dB-Hz.

## 1. Saturation at ±300 kHz: why 3.1 to 3.9 dB in phase 2 and about 0.5 dB in phase 3

TODO

<!-- table saturation_tones -->
<!-- end -->

<!-- table saturation_messages -->
<!-- end -->

## 2. Memory for HD DATA and LRD side by side

What HD DATA holds, and why it cannot give a part of it away for a while:

<!-- table hd_memory -->
<!-- end -->

* The block is claimed when an M17 session opens with HD DATA wanted and given back when it is not wanted any more. That is minutes or hours, not the length of a burst. The two large parts for a computer (4,513 B) are idle without one, but they belong to the same structure and the same owner. Lending them would mean changing HD DATA; that is not proposed.
* LRD needs its memory at a moment that nobody can choose: when a burst comes in.

So in parallel means: LRD's memory stands beside the 7,912 B, in static RAM of its own.

<!-- table lifetimes -->
<!-- end -->

* Every hand-over happens within one block of samples, in the `dmr` task, with nothing to wait for. The parts share their bytes, so the peak is the largest line, not the sum.
* The decoded bits and the tag outlive the shared part. They stay until the next burst's front is recognised, 9 s or more after the last one ended. The radio task copies them within one poll.

## 3. An acquisition detector that does not hold HD DATA's memory

TODO

<!-- table detector -->
<!-- end -->

<!-- table detector_cost -->
<!-- end -->

## 4. The stack, and S1's 20 bytes

S1's figure is the modem's task as FP3.1 has it: 2,048 B of stack, 1,156 B deepest chain, 68 B that the operating system saves, 128 B margin of the tool. 696 B are left, the project's floor is 676, so 20 B may be used.

<!-- table stack_paths -->
<!-- end -->

Frame by frame, from the call graph of the linked image (`integration/stack_paths.py`; all of it in [`results/stack/`](../results/stack)):

| Ordinary modem, deepest | frame | sum | LRD, deepest | frame | sum |
|---|---:|---:|---|---:|---:|
| `dmr_task` | 100 | 100 | `dmr_task` | 100 | 100 |
| `hrc7000_air_poll` | 40 | **140** | `hrc7000_air_poll` | 40 | **140** |
| `air_softmodem_rx` | 104 | 244 | `lrd_samples` (the hook) | 4 | 144 |
| `filtered` … `lock`, 10 calls | 320 | 564 | `lrd_svc_samples` | 24 | 168 |
| `progress`, `deliver`, `rx_frame` twice | 180 | 744 | `lrd_block` | 48 | 216 |
| `m17_stream_decode` | 148 | 892 | `due` | 12 | 228 |
| `conv_decode` | 112 | 1,004 | `search` | 104 | 332 |
| `fec_conv_decode` | 152 | **1,156** | `at_bin`, `evidence` | 60 | **392** |

* **The two chains never stand on the stack together.** `hrc7000_air_poll` calls the modem, the modem returns, then it calls LRD. Only the first 140 B are common. LRD ends 764 B above the modem's deepest point.
* **The 20 B are a limit for the common part and for the modem's own chain, not for LRD's branch.** LRD adds nothing to either. That is why 696 B are free before and after.
* **It is easy to break.** With the hook compiled into its caller, the common part grows: TODO.
* The counter of the compiled code saw 224 B below `lrd_svc_samples` at run time: 48 + 12 + 104 + 12 + 48. Both ways of looking give the same number.
* **The decoder does not need a task of its own** (S7 had left 1 to 2 KB for one). It runs in the same place, 80 steps a block.
* **`radio` task:** LRD's deepest chain there is 4 B short of the deepest that exists. It is called by the trial from `radio_m17_poll`, which itself is called from the scanner's depth. 200 B of it are the trial's own caller. The product's caller should be placed in the task's main loop; then a kilobyte is between them.
* Static analysis is not a measurement. It counts pointers as the tool resolves them and functions without a call graph as 64 B. The stack marks on a radio decide.

## 5. How long a transaction should be

Time runs from the operator's key to the confirmation. Everything counts: front, data, 550 ms, answer, decoding.

| Content | Recommended | Burst | Ordinary try first | Latest confirmation seen |
|---|---:|---:|---:|---:|
| **Text** (448 bits) | **30 s in all** | 1040 tones, 23.4 s ("27 s" format) | yes, 2.9 s | TEXT |
| **GPS position** (96 bits) | **18 s in all** | 440 tones, 11.4 s ("15 s" format) | yes, 2.9 s | 14.8 s + 2.9 s |
| **Telemetry, short** (96 bits) | **18 s in all**, the same burst as a position | 440 tones | yes | as above |
| **Telemetry, long** (176 bits) | **23 s in all** | 690 tones, 16.4 s ("20 s" format) | yes, 2.9 s | 19.9 s + 2.9 s |

Why these:

* **Text.** From 20 to 25 s the threshold improves by 0.6 dB, from 25 to 27 s by 0.3, from 27 to 30 s by another 0.3. The last three seconds buy more when the ordinary message is tried in them: most messages then need no burst at all. That plan has the threshold of the 27 s burst.
* **Position.** 10 to 15 s gains 0.8 dB. Beyond 15 s nothing that can be measured: the answer, always 144 tones, fails first. A longer burst is only a longer time on the air.
* **Telemetry with 176 bits.** 15 to 20 s gains 0.4 dB. In 96 bits it is as good as a position and shorter; use that whenever the values fit.
* **Three bursts, no more:** 440, 690 and 1040 tones. The 1190-tone burst stays in the tables as the reference for comparisons and is not recommended for production.
* **The deadline of 30 s is kept by the transaction's clock**, not by the sum of the parts: a burst that would not fit with its answer is not begun.
* No position or telemetry was simulated with the ordinary try in front. The two parts were measured one by one; the sums in the table are sums.

Moving, 90 % confirmed, dB-Hz:

<!-- table transactions_fading -->
<!-- end -->

These times assume that the transmitter may send without a pause for 11 to 24 s. **Heat, duty cycle and the key's reading during a burst are not known.** Pauses of 100 ms every 2.5 s cost 0.1 dB in the simulation.

## 6. False messages and false confirmations

TODO

<!-- table statistics -->
<!-- end -->

<!-- table statistics_words -->
<!-- end -->

<!-- table statistics_answers -->
<!-- end -->

## 7. What S7 can review now

"Ready for review" means: finished, tested, and nothing in it waits for a radio. It does not mean ready to merge.

| Part | Ready for an integration review | Why, and what is missing |
|---|---|---|
| `lrd_code.c`: sequences, checksum, sender's tones | **yes** | the same tones as Python for every format, tail-biting included |
| `lrd_msg.c`: position, telemetry, text | **yes** | round trips, garbage input, both text tables. Reads and writes only what it is given |
| `lrd_link.c`: tries, deadline, repeats, cancel | **yes** | no clock, no hardware, every way out tested, wrap of the clock included |
| `lrd_rx.c`, `lrd50.h`: finder, tracker, decoder, answer search | **yes, as code** | compiled for the radio it gives the same results as on the computer. Its two constants, gain and high-pass, come from S1's recordings |
| ... with `PACK` (the proposed small layout) | **yes, as code** | newest part, about 30 lines, same tests; nobody but its author has read it |
| `integration/lrd_svc.c`: two tasks, one memory | **as a design** | tested in one thread only. The order in which single bytes are written between `dmr` and `radio` needs S7's eyes and a test under the real scheduler |
| the hook in `hrc7000_air.c` | **as a proposal** | three small patches, exact text in `trial.py`; measured in an image, never run |
| the supply of tones, `lrd_svc_tx` | **as an interface** | the transmitter's side does not exist: keying, register sequence, transmit lock, time-out |
| `lrd_trial.c` | no | a stand-in so that the linker keeps everything |
| screen, pairing numbers, settings | no | not written |
| reading the key during a burst | no | open question to the hardware |

A sensible order: `lrd_code`, `lrd_msg`, `lrd_link` first, they can be merged behind a switch without touching a hot file. Then `lrd_rx` with its hook, receive only. The service's sending half last, after S1 has shown that the phase survives the detector.
