<!-- SPDX-License-Identifier: MIT -->
# Before the integration review: open questions and their answers

**SIMULATION, BUILD and COUNTED instructions. Nothing here was measured on a radio.** Levels are C/N0 in dB-Hz.

## 1. Saturation at ±300 kHz: why 3.1 to 3.9 dB in phase 2 and about 0.5 dB in phase 3

**Both figures are right. They answer different questions about different tones.** Phase 2's is the whole loss of long, weak single tones against an ideal IQ receiver. Phase 3's is what the stop alone adds to the level at which whole coded messages of 20 ms tones get through.

**The figure of phase 3 itself was too kind.** "About 0.5 dB" came from 40 bursts a level with different noise for every case. Measured on the same noise with and without the stop:

<!-- table saturation_paired -->

| C receiver, 50 symbols/s, the same noise with and without the stop | 90 % decoded, dB-Hz | 95 % interval | cost of the stop, dB | 95 % interval |
|---|---:|---:|---:|---:|
| no stop | 21.61 | 21.50–21.72 | – | – |
| the detector stops at 300 kHz | 22.28 | 22.18–22.37 | **+0.67** | +0.56 to +0.78 |
| the detector stops at 100 kHz | 23.55 | 23.45–23.64 | **+1.94** | +1.80 to +2.08 |

<!-- end -->

So the figure to use is **0.7 dB**. It replaces the 0.4 dB in the older table of faults. The last steps of the next table come from a smaller run (60 bursts a level) and agree with it within their error.

One thing changed at a time, from phase 2's figure to phase 3's:

<!-- table saturation_steps -->

| One step after the other | from 30 ms: loss, dB | step | from 60 ms: loss, dB | step |
|---|---:|---:|---:|---:|
| phase 2's figure, simulated again: single tones at 9 dB, stop simulated at 6 MHz, against an IQ receiver | 2.89 |  | 3.74 |  |
| **sample rate:** the stop computed exactly | 2.95 | +0.06 | 3.85 | +0.11 |
| **reference:** only what the stop adds; a detector that never stops loses the rest, too | 1.75 | -1.19 | 2.95 | -0.90 |
| **waveform:** tones three times as far apart | 1.46 | -0.29 | 2.62 | -0.33 |
| **tone length:** 20 ms, still 9 dB a tone | 1.04 | -0.42 | 1.04 | -1.58 |
| **level:** 22 dB-Hz, where the new mode works | 0.91 | -0.12 | 0.91 | -0.12 |
| **criterion:** 90 % of whole coded messages, Python | 0.84 | -0.08 | 0.84 | -0.08 |
| **receiver:** the same in C | 0.76 | -0.08 | 0.76 | -0.08 |

<!-- end -->

| Asked for | Finding |
|---|---|
| **Waveform** | Tones 200 Hz apart instead of 67 Hz lose about 0.3 dB less. The false turns of the phase make noise that is strongest near the tone itself |
| **Symbol duration** | **The largest real effect.** Every false turn shifts the phase for good, so the phase walks at random: about 70 rad² a second at ±300 kHz, nearly the same at every level tried. Within a 20 ms tone that is 1.5 rad², within 30 ms 2.2, within 60 ms 4.4. The longer the tone, the more of its energy is lost |
| **Sample rate of the simulation** | **It works the other way and does not explain the smaller figure.** At 768 kHz the stop is all but invisible (walk of 3 rad²/s instead of 70): phase 1's error. 1.5 MHz shows a good half, 3 MHz some 85 %, 6 MHz some 95 %. Phase 3 computes the stop exactly, which is the harshest of all |
| **Front-end model** | The same detector, noise bandwidth, filter and rounding in both phases. Only the way the stop is computed changed, see the line above |
| **Criterion** | 0.9 to 1.2 dB of phase 2's figure are not the stop's: every discriminator loses that against IQ, and phase 3's reference has lost it already. And a coded message feels less than a single tone: it works at 4 to 5 dB a tone, where tones are wrong anyway and the code averages over them. For 20 ms tones this step is small, 0.1 to 0.2 dB |

What follows:

* **Do not carry this figure over to longer tones.** For LRD-M's 60 ms tones phase 2's warning stands unchanged. It is one more reason for 20 ms.
* All this is for ±300 kHz. Closer stops cost more: ±100 kHz 1.9 dB, ±50 kHz 3.4, ±20 kHz 7.9 ([table](HARDWARE_UNCERTAINTY.md#one-fault-at-a-time)). **Where the radio's detector stops is not known.**
* Everything here is one model of a detector. No recording has confirmed it.

Every step, with its range:

<!-- table saturation_tones -->

| Tones | C/N0, dB-Hz | no stop, against IQ | the stop alone, simulated at 768 kHz | 1.5 MHz | 3 MHz | 6 MHz | exact (95 %) | all, against IQ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 50/s: 20 ms, +-100 +-300 Hz | 26.0 (9.0 dB a tone) | 1.2 | +0.0 | +0.5 | +0.9 | +1.0 | **+1.0** (0.9 to 1.2) | 2.2 |
| 50/s: 20 ms, +-100 +-300 Hz | 22.0 (5.0 dB a tone) | 1.0 | +0.0 | +0.6 | +0.8 | +0.9 | **+0.9** (0.8 to 1.1) | 1.9 |
| 50/s: 20 ms, +-100 +-300 Hz | 24.0 (7.0 dB a tone) | 1.0 | +0.0 | +0.6 | +0.8 | +0.9 | **+1.0** (0.9 to 1.1) | 2.0 |
| 30 ms, +-33 +-100 Hz (LRD-M) | 24.2 (9.0 dB a tone) | 1.2 | +0.1 | +1.0 | +1.5 | +1.7 | **+1.8** (1.6 to 2.0) | 2.9 |
| 30 ms, +-33 +-100 Hz (LRD-M) | 22.0 (6.8 dB a tone) | 0.8 | +0.1 | +0.9 | +1.2 | +1.4 | **+1.4** (1.3 to 1.6) | 2.3 |
| 30 ms, +-33 +-100 Hz (LRD-M) | 24.0 (8.8 dB a tone) | 1.2 | +0.1 | +0.9 | +1.4 | +1.6 | **+1.7** (1.5 to 1.8) | 2.9 |
| 60 ms, +-33 +-100 Hz (LRD-M) | 21.2 (9.0 dB a tone) | 0.9 | +0.2 | +1.7 | +2.5 | +2.8 | **+2.9** (2.7 to 3.3) | 3.8 |
| 60 ms, +-33 +-100 Hz (LRD-M) | 22.0 (9.8 dB a tone) | 1.1 | +0.1 | +1.7 | +2.5 | +2.9 | **+3.0** (2.8 to 3.2) | 4.1 |
| 60 ms, +-33 +-100 Hz (LRD-M) | 24.0 (11.8 dB a tone) | 1.0 | +0.2 | +2.7 | +3.7 | +4.0 | **+4.2** (3.8 to 4.9) | 5.2 |
| 30 ms, +-100 +-300 Hz | 24.2 (9.0 dB a tone) | 1.1 | +0.1 | +0.9 | +1.3 | +1.4 | **+1.5** (1.3 to 1.6) | 2.5 |
| 30 ms, +-100 +-300 Hz | 22.0 (6.8 dB a tone) | 0.9 | +0.1 | +0.6 | +0.9 | +1.1 | **+1.1** (1.0 to 1.2) | 2.0 |
| 30 ms, +-100 +-300 Hz | 24.0 (8.8 dB a tone) | 1.1 | +0.0 | +0.8 | +1.2 | +1.4 | **+1.4** (1.3 to 1.6) | 2.6 |
| 60 ms, +-100 +-300 Hz | 21.2 (9.0 dB a tone) | 1.2 | +0.1 | +1.7 | +2.4 | +2.6 | **+2.6** (2.4 to 2.9) | 3.8 |
| 60 ms, +-100 +-300 Hz | 22.0 (9.8 dB a tone) | 1.0 | +0.1 | +1.7 | +2.5 | +2.7 | **+2.8** (2.6 to 3.1) | 3.8 |
| 60 ms, +-100 +-300 Hz | 24.0 (11.8 dB a tone) | 0.9 | -0.1 | +2.1 | +3.1 | +3.3 | **+3.5** (3.0 to 4.1) | 4.4 |

<!-- end -->

<!-- table saturation_messages -->

| Whole bursts, 90 % decoded | receiver | detector | dB-Hz (90 % interval) | cost of the stop |
|---|---:|---:|---:|---:|
| 50/s | C | no stop | 21.5 (21.4–21.7) | – |
| 50/s | C | stop, exact | 22.2 (22.1–22.4) | +0.8 dB |
| 50/s | C | stop, 768 kHz | 21.5 (21.3–21.7) | -0.0 dB |
| 50/s | C | stop, 3 MHz | 22.2 (22.1–22.4) | +0.7 dB |
| 50/s | Python | no stop | 21.5 (21.4–21.7) | – |
| 50/s | Python | stop, exact | 22.4 (22.2–22.6) | +0.8 dB |
| LRD-M 30 ms | Python | no stop | 20.9 (20.7–21.0) | – |
| LRD-M 30 ms | Python | stop, exact | 22.1 (22.0–22.3) | +1.2 dB |
| LRD-M 30 ms | Python | stop, 768 kHz | 21.0 (20.8–21.2) | +0.1 dB |
| LRD-M 30 ms | Python | stop, 3 MHz | 22.0 (21.9–22.2) | +1.1 dB |
| LRD-M 60 ms | Python | no stop | 20.5 (20.4–20.7) | – |
| LRD-M 60 ms | Python | stop, exact | 23.3 (23.1–23.4) | +2.8 dB |

<!-- end -->

## 2. Memory for HD DATA and LRD side by side

What HD DATA holds, and why it cannot give a part of it away for a while:

<!-- table hd_memory -->

| HD DATA | what | in use while | bytes |
|---|---:|---:|---:|
| `rx` | receiver of one object at a time | HD DATA is on | 564 |
| `s` | scratch of its decoder | a frame is decoded | 48 |
| `work` | its Viterbi decoder | a frame is decoded | 2,736 |
| `ring` | frames on their way to a computer | a program on the computer listens | 1,560 |
| `burst` | a burst that a computer prepares | a program on the computer sends | 2,953 |
| `rest` | flags, counters, alignment | HD DATA is on | 47 |
| `whole` | m17hd_data_t in m17l_pool | from the opening of an M17 session with HD DATA wanted until it is not wanted any more | 7,908 |
| `pool` | m17l_pool | always there, one owner | 7,912 |
| `session` | m17hd_session_t in the vocoder's block | an M17 channel is open with HD on | 3,308 |

<!-- end -->

* The block is claimed when an M17 session opens with HD DATA wanted and given back when it is not wanted any more. That is minutes or hours, not the length of a burst. The two large parts for a computer (4,513 B) are idle without one, but they belong to the same structure and the same owner. Lending them would mean changing HD DATA; that is not proposed.
* LRD needs its memory at a moment that nobody can choose: when a burst comes in.

So in parallel means: LRD's memory stands beside the 7,912 B, in static RAM of its own.

<!-- table lifetimes -->

| LRD | alive | K = 9, 64 rows | K = 9, four-bit (proposed) | K = 7 |
|---|---:|---:|---:|---:|
| always: filters, ring, position, tag, decoded bits | from switching LRD on to switching it off | 456 | 456 | 456 |
| finder | searching: until the closing word is recognised, then copied out (12 bytes) and overwritten at once | 2,732 | 2,732 | 2,732 |
| soft values + tracker | receiving: 9.4 s (96 bits), 14.4 s (176) or 21.4 s (448, 1040 tones) | 1,792 | 1,792 | 1,792 |
| soft values + decoder | decoding: 4 to 9 blocks, 0.13 to 0.29 s | 3,908 | 2,724 | 1,988 |
| answer search | after an own burst: 3.5 s | 2,368 | 2,368 | 2,368 |
| sender or the tones of an answer | while either goes out; stands beside the receiver | 144 | 144 | 144 |
| **most at one time** |  | **4,508** | **3,332** | **3,332** |

<!-- end -->

* Every hand-over happens within one block of samples, in the `dmr` task, with nothing to wait for. The parts share their bytes, so the peak is the largest line, not the sum.
* The decoded bits and the tag outlive the shared part. They stay until the next burst's front is recognised, 9 s or more after the last one ended. The radio task copies them within one poll.

## 3. An acquisition detector that does not hold HD DATA's memory

**Yes, and it does not have to be a detector alone. The whole receiver fits into the memory that the search needs anyway: 3,188 B, all its own.** HD DATA's block is never touched, so nobody has to give way and nothing has to be claimed when a burst comes in.

How: the search needs 2,732 B whatever follows. Receiving needs less. Only decoding needed more, 1,176 B, because it held one byte a soft value beside its trellis. Packed to four bits before the first trellis step, and with 48 rows instead of 64, decoding fits, too.

* The price is the "against K = 9" column: well under a tenth of a dB, and it is there whether HD DATA is on or off.
* **A smaller detector does not pay.** For trimmed radios the search can look at ±450 Hz only and shrinks by 1,260 B, but the receiver behind it does not: soft values and decoder need 2,724 B. That memory would have to come from somewhere in the middle of a burst. The only place is HD DATA's block, held as long as HD DATA is on. The burst would be found and then lost.
* A narrow search hears no better. It only costs less time.
* **What is parallel and what is not:** memory and stack, yes, by compiler and linker. Hearing both: the LRD receiver runs behind the ordinary modem on the same samples and keeps nothing from it. Processor time is the open point, see below.
* One radio has one transmitter and one frequency. While it sends, it hears neither.

<!-- table detector -->

| Receiver | looks for carriers | search alone | receiver, whole | whole burst, 90 % | against K = 9 (95 %) | code alone | noise opens it |
|---|---:|---:|---:|---:|---:|---:|---:|
| K = 9, 64 rows | ±1100 Hz | 2,732 B | 4,364 B | 21.4 | – | +0.00 dB | – |
| K = 9, 48 rows | ±1100 Hz | 2,732 B | 3,852 B | 21.5 | +0.06 (+0.03 to +0.10) | +0.06 dB | – |
| **K = 9, 48 rows, four-bit (proposed)** | ±1100 Hz | 2,732 B | 3,188 B | 21.5 | +0.06 (+0.02 to +0.11) | +0.09 dB | 29 times in 10 h |
| K = 7 | ±1100 Hz | 2,732 B | 3,188 B | 21.7 | +0.25 (+0.15 to +0.37) | +0.27 dB | – |
| the same, ±700 Hz | ±700 Hz | 1,952 B | 3,180 B | 21.5 | +0.10 (-0.02 to +0.23) | as above | 26 times in 10 h |
| the same, ±450 Hz | ±450 Hz | 1,472 B | 3,180 B | 21.5 | +0.08 (-0.05 to +0.23) | as above | 13 times in 10 h |

<!-- end -->

<!-- table detector_cost -->

| Block of 32 ms, compiled for the radio | same results as on the computer | instructions, worst | load, worst (ESTIMATE) | stack |
|---|---:|---:|---:|---:|
| k9-tight, search | 40 of 40 | 421,972 | 9.1–15.2 % | 224 B |
| k9-tight, data | 40 of 40 | 209,942 | 4.3–7.4 % | 220 B |
| k9-tight, decoding | 40 of 40 | 496,613 | 10.6–16.5 % | 156 B |
| k9-tight, answer | 40 of 40 | 367,610 | 8.3–13.6 % | 184 B |
| HD DATA, one frame through its decoder (FP3.1's source) | – | 477,048 | 9.8–15.9 % | 128 B |

<!-- end -->

### Is the small receiver as good as the one that all other pages measured?

Transactions, fading, faults and false alarms were measured with 64 rows and unpacked soft values. The proposed layout went through the cases that could tell them apart, on the same samples:

<!-- table tight_bursts -->

| Whole bursts, the same samples for both | level, dB-Hz | K = 9, 64 rows | **proposed** | only the first read it | only the proposed one read it | bursts |
|---|---:|---:|---:|---:|---:|---:|
| steady | 20.7 | 35.0 % | 28.5 % | 16 | 3 | 200 |
| steady | 21.3 | 86.5 % | 81.5 % | 11 | 1 | 200 |
| steady | 21.9 | 97.0 % | 96.5 % | 1 | 0 | 200 |
| fading 1 Hz | 24.0 | 65.5 % | 65.5 % | 0 | 0 | 200 |
| fading 1 Hz | 27.0 | 91.0 % | 91.0 % | 0 | 0 | 200 |
| fading 10 Hz | 22.5 | 69.0 % | 61.0 % | 17 | 1 | 200 |
| fading 10 Hz | 23.5 | 89.0 % | 88.5 % | 1 | 0 | 200 |
| fading 36 Hz | 23.5 | 11.0 % | 4.5 % | 13 | 0 | 200 |
| fading 36 Hz | 25.0 | 86.5 % | 85.0 % | 4 | 1 | 200 |
| strong | 40.0 | 100.0 % | 100.0 % | 0 | 0 | 200 |
| strong | 60.0 | 100.0 % | 100.0 % | 0 | 0 | 200 |
| strong | 80.0 | 100.0 % | 100.0 % | 0 | 0 | 200 |
| strong, fading 36 Hz | 60.0 | 100.0 % | 100.0 % | 0 | 0 | 200 |
| position format | 20.7 | 88.5 % | 88.5 % | 0 | 0 | 200 |
| position format | 21.3 | 94.5 % | 94.5 % | 0 | 0 | 200 |
| ten blocks lost | 21.3 | 82.0 % | 75.5 % | 16 | 3 | 200 |
| ten blocks lost | 40.0 | 100.0 % | 100.0 % | 0 | 0 | 200 |
| detector clips at 5.6 kHz | 21.6 | 92.5 % | 91.5 % | 2 | 0 | 200 |
| detector clips at 5.6 kHz | 60.0 | 100.0 % | 100.0 % | 0 | 0 | 200 |

<!-- end -->

<!-- table tight_exchanges -->

| Whole transactions, the proposed receiver at both ends |  | confirmed, 90 % (90 % interval) | 20 dB above | latest confirmation | exchanges | wrong text | shown twice | false confirmation |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| text 30 s, ordinary first | steady | 22.1 (22.0–22.2) | 100 % | 29.5 s | 750 | 0 | 0 | 0 |
| text 30 s, ordinary first | 36 Hz | 26.0 (25.8–26.7) | 100 % | 28.9 s | 750 | 0 | 0 | 0 |
| position 15 s | steady | 21.4 (21.2–21.5) | 100 % | 14.8 s | 750 | 0 | 0 | 0 |
| position 15 s | 36 Hz | 24.8 (24.7–25.5) | 100 % | 14.8 s | 750 | 0 | 0 | 0 |
| telemetry 20 s | steady | 21.5 (21.4–21.7) | 100 % | 19.8 s | 750 | 0 | 0 | 0 |
| telemetry 20 s | 36 Hz | 24.9 (24.7–26.0) | 100 % | 19.8 s | 750 | 0 | 0 | 0 |

<!-- end -->

**Nearly: it is about 0.1 dB behind at the threshold, and equal everywhere above it.** At the edge it loses a few bursts in a hundred that the larger one still reads, hardly ever the other way round. Whole transactions differ by up to 0.2 dB from those on the other pages, which is also their error. No wrong text, no false confirmation.

Compiled for the radio's processor it gives the same results as on the computer, 40 stretches of 40.

### Both at once: the processor

<!-- table cpu_together -->

| In one 32 ms block, worst case | LRD | ordinary modem (S1, on noise) | HD DATA's decoder, one frame | together | of 32 ms |
|---|---:|---:|---:|---:|---:|
| search | 9–15 % | 8.5 % | – | **18–24 %** | up to 7.6 ms |
| decoding a burst | 11–17 % | 8.5 % | – | **19–25 %** | up to 8.0 ms |
| search while HD DATA comes in | 9–15 % | 8.5 % | 10–16 % | **27–40 %** | up to 12.7 ms |
| decoding while HD DATA comes in | 11–17 % | 8.5 % | 10–16 % | **29–41 %** | up to 13.1 ms |

<!-- end -->

* LRD and HD DATA: **instructions counted** on the compiled code, cycles **estimated** between two bounds. The ordinary modem's 8.5 % is S1's estimate, on noise. While M17 or HD traffic comes in, the modem and the framer behind it do more than that. How much is not in this sum.
* **No deadline is in danger by this estimate:** the worst block needs less than half of its 32 ms.
* **S7's own limit is.** Finder and modem together should stay under 30 % in the busiest half. On noise the upper estimate keeps it. With HD DATA coming in at the same time it does not. The sum is pessimistic: worst block upon worst block at the slower bound. But nothing here proves that it is too pessimistic.
* Not in the sum either: interrupts, display, GPS, USB, and memory that slows down when two users want it.
* If a radio shows that it is too much: compile the search with `-O2` (a sixth less, 1.6 KB of flash), decode in smaller pieces (40 steps a block; it then takes twice as long), or let the search rest while HD DATA frames arrive. None of it is implemented except `-O2`.

## 4. The stack, and S1's 20 bytes

S1's figure is the modem's task as FP3.1 has it: 2,048 B of stack, 1,156 B deepest chain, 68 B that the operating system saves, 128 B margin of the tool. 696 B are left, the project's floor is 676, so 20 B may be used.

<!-- table stack_paths -->

| Image | task | chain | bytes | free after port and margin | over the floor of 676 |
|---|---:|---:|---:|---:|---:|
| without LRD | `radio` | deepest of the task | 2,092 | 816 | – |
| without LRD | `dmr` | deepest of the task | 1,156 | 696 | 20 |
| with LRD, lent memory | `radio` | deepest of the task | 2,092 | 816 | – |
| with LRD, lent memory | `radio` | deepest through LRD | 2,088 | 820 | – |
| with LRD, lent memory | `dmr` | deepest of the task | 1,156 | 696 | 20 |
| with LRD, lent memory | `dmr` | deepest through LRD | 392 | 1,460 | 784 |
| **preferred:** own memory, four-bit | `radio` | deepest of the task | 2,092 | 816 | – |
| **preferred:** own memory, four-bit | `radio` | deepest through LRD | 2,088 | 820 | – |
| **preferred:** own memory, four-bit | `dmr` | deepest of the task | 1,156 | 696 | 20 |
| **preferred:** own memory, four-bit | `dmr` | deepest through LRD | 392 | 1,460 | 784 |
| lent, hook compiled into its caller | `radio` | deepest of the task | 2,092 | 816 | – |
| lent, hook compiled into its caller | `radio` | deepest through LRD | 2,088 | 820 | – |
| lent, hook compiled into its caller | `dmr` | deepest of the task | 1,156 | 696 | 20 |
| lent, hook compiled into its caller | `dmr` | deepest through LRD | 388 | 1,464 | 788 |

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
* **It depends on the compiler.** In an earlier form the hook, compiled into its caller, made the common frame 12 B larger: 12 of the 20 usable bytes gone. With the final code the same trial (`k9-inlined-hook`) changes nothing. The hook stays `noinline`, so that no later change decides this by accident, and `make stack-check` decides, not this page.
* The counter of the compiled code saw 224 B from `lrd_block` downwards while it ran: 48 + 12 + 104 + 12 + 48. Both ways of looking give the same number.
* **The decoder does not need a task of its own** (S7 had left 1 to 2 KB for one). It runs in the same place, 80 steps a block.
* **`radio` task:** LRD's deepest chain there is 4 B short of the deepest that exists. It is called by the trial from `radio_m17_poll`, which itself is called from the scanner's depth. 200 B of it are the trial's own caller. The product's caller should be placed in the task's main loop; then a kilobyte is between them.
* Static analysis is not a measurement. It counts pointers as the tool resolves them and functions without a call graph as 64 B. The stack marks on a radio decide.

## 5. How long a transaction should be

Time runs from the operator's key to the confirmation. Everything counts: front, data, 550 ms, answer, decoding.

| Content | Recommended | Burst | Ordinary try first | Latest confirmation seen |
|---|---:|---:|---:|---:|
| **Text** (448 bits) | **30 s in all** | 1040 tones, 23.4 s ("27 s" format) | yes, 2.9 s | 29.6 s |
| **GPS position** (96 bits) | **18 s in all** | 440 tones, 11.4 s ("15 s" format) | yes, 2.9 s | 14.8 s + 2.9 s |
| **Telemetry, short** (96 bits) | **18 s in all**, the same burst as a position | 440 tones | yes | as above |
| **Telemetry, long** (176 bits) | **23 s in all** | 690 tones, 16.4 s ("20 s" format) | yes, 2.9 s | 19.9 s + 2.9 s |

Why these:

* **Text.** From 20 to 25 s the threshold improves by 0.6 dB, from 25 to 27 s by 0.3, from 27 to 30 s by another 0.3. The last three seconds buy more when the ordinary message is tried in them: most messages then need no burst at all. That plan has the threshold of the 27 s burst.
* **Position.** 10 to 15 s gains 0.8 dB. Beyond 15 s nothing that can be measured: the answer, always 144 tones, fails first. A longer burst is only a longer time on the air.
* On the move a position gains up to 0.9 dB at 1 Hz from 20 s, nothing at 36 Hz. Not enough to occupy the channel a third longer for every position.
* **Telemetry with 176 bits.** 15 to 20 s gains 0.4 dB standing still and about 1 dB on the move. In 96 bits it is as good as a position and shorter; use that whenever the values fit.
* **Three bursts, no more:** 440, 690 and 1040 tones. The 1190-tone burst stays in the tables as the reference for comparisons and is not recommended for production.
* **The deadline of 30 s is kept by the transaction's clock**, not by the sum of the parts: a burst that would not fit with its answer is not begun.
* No position or telemetry was simulated with the ordinary try in front. The two parts were measured one by one; the sums in the table are sums.

Moving, 90 % confirmed, dB-Hz (– : not simulated):

<!-- table transactions_fading -->

| Confirmed, 90 %, dB-Hz | 1 Hz | 10 Hz | 36 Hz |
|---|---:|---:|---:|
| text 30 s | 27.3 | 23.9 | 25.5 |
| text 30 s, ordinary first | 27.5 | 24.2 | 26.2 |
| position 15 s | 26.9 | 22.9 | 24.6 |
| text 27 s | 27.7 | – | 26.0 |
| position 20 s | 26.0 | – | 24.9 |
| telemetry 15 s | 27.6 | – | 25.8 |
| telemetry 20 s | 26.2 | – | 24.9 |

<!-- end -->

These times assume that the transmitter may send without a pause for 11 to 24 s. **Heat, duty cycle and the key's reading during a burst are not known.** Pauses of 100 ms every 2.5 s cost 0.1 dB in the simulation.

## 6. False messages and false confirmations

**No false message and no false confirmation was seen in any experiment.** What that proves is only the upper end of an interval. Where nothing was seen, the table gives the one-sided 95 % bound; else the exact two-sided 95 % interval (Clopper-Pearson, Poisson for hours).

<!-- table statistics -->

| Kind | case | events | in | 95 % interval |
|---|---:|---:|---:|---:|
| taken for a burst | noise | 56 | 20 h | 2.1 to 3.6 an hour |
| taken for a burst | M17-like, 60 dB-Hz | 15 | 5 h | 1.7 to 4.9 an hour |
| taken for a burst | HD-like, 60 dB-Hz | 10 | 5 h | 0.96 to 3.7 an hour |
| taken for a burst | M17-like, 40 dB-Hz | 7 | 5 h | 0.56 to 2.9 an hour |
| taken for a burst | voice-like FM, 60 dB-Hz | 1 | 5 h | 0.0051 to 1.1 an hour |
| taken for a burst | drifting carrier, 40 dB-Hz | 14 | 5 h | 1.5 to 4.7 an hour |
| taken for a burst | tone FM, 50 dB-Hz | 8 | 5 h | 0.69 to 3.2 an hour |
| taken for a burst | other people's LRD, 30 dB-Hz | 851 | 5 h | 1.6e+02 to 1.8e+02 an hour |
| false message | all of these, 16 pairs known (767 words came to the checksum) | 0 | 55 h | under 0.054 an hour |
| false message | noise alone, 16 pairs known | 0 | 20 h | under 0.15 an hour |
| false message | a wrong text in a whole exchange | 0 | 25,450 exchanges | under 1.2 × 10^-4 an exchange |
| false message | a message shown twice (only those that try the ordinary way first) | 0 | 4,350 exchanges | under 6.9 × 10^-4 an exchange |
| false answer | a confirmation although the message had not arrived (only those in which no answer was on the air) | 0 | 6,983 exchanges | under 4.3 × 10^-4 an exchange |
| false answer | noise | 0 | 40,032 windows | under 7.5 × 10^-5 a window |
| false answer | answers to other pairs | 0 | 40,128 windows | under 7.5 × 10^-5 a window |
| false answer | answers to my other messages | 0 | 40,128 windows | under 7.5 × 10^-5 a window |
| false answer | bursts of random tones | 0 | 40,128 windows | under 7.5 × 10^-5 a window |
| false answer | all of the four | 0 | 160,416 windows | under 1.9 × 10^-5 a window |
| false answer | traffic of false.csv | 0 | 59,400 windows | under 5.0 × 10^-5 a window |

<!-- end -->

How to read it:

* **"Taken for a burst" is not a false message.** The finder believed noise or another signal for a while and gave it up, or the checksum refused it. Nothing reaches the screen. The receiver is deaf for other bursts for that time.
* **Two corrections to what was said before.** A false confirmation can only happen in an exchange in which no answer was on the air, a message can only be shown twice where the ordinary try comes first. Earlier texts counted all exchanges. The table counts only those that could have failed.
* The rows for whole exchanges mix levels, plans and fading. They are a test of the program, not the chance of an error in one's own valley.

### The checksum

Zero in some hours says little about a chance of one in millions. So the checksum was given two hundred million wrong words directly, and each was tried against 65,536 pairs at once:

<!-- table statistics_words -->

| Words given to the checksum | bits | words | accepted by one of 65,536 pairs | expected at 2^-24 a pair | one word, 8 pairs known (95 %) |
|---|---:|---:|---:|---:|---:|
| random words | 96 | 100,000,000 | 390,071 | 390,620 | 4.8 × 10^-7 (up to 4.8 × 10^-7) |
| random words | 448 | 100,000,000 | 391,505 | 390,620 | 4.8 × 10^-7 (up to 4.8 × 10^-7) |
| the decoder's words from noise | 96 | 200,000 | 791 | 781 | 4.8 × 10^-7 (up to 5.2 × 10^-7) |
| the decoder's words from noise | 448 | 200,000 | 777 | 781 | 4.7 × 10^-7 (up to 5.1 × 10^-7) |

<!-- end -->

* **A wrong word passes for one known pair with 6.0 × 10^-8, as a 24-bit checksum should.** With 8 known pairs: once in 2.1 million wrong words. The wrong words that the decoder really makes from noise behave the same.
* **How often a wrong word comes to the checksum** is the "taken for a burst" rate at most. One such word an hour, day and night, with 8 known pairs means one false message in about 240 years (calculated, not observed).
* **A correctly received message for another pair can never pass:** the pair is part of the checksum, and the same bits with another pair always give another value. No statistics needed.
* The pair number is **no authentication**. Whoever wants to can send a message that passes.

### The answer

An answer is believed when its evidence reaches 23.75 nats. No window ever came near. To see more than "zero in 160,000", the highest evidence of every window was kept and compared with what the design expects (24 places times 71 frequencies tried in each):

<!-- table statistics_answers -->

| Share of windows whose evidence ever reached | 4 nats | 6 nats | 8 nats | 10 nats | 12 nats | 14 nats | 16 nats | **23.75 (believed)** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| noise, 40,032 windows | 1 | 0.98 | 0.44 | 0.085 | 0.013 | 0.0018 | 2.0 × 10^-4 | 0 (under 7.5 × 10^-5) |
| answers to other pairs, 40,128 windows | 1 | 0.92 | 0.37 | 0.073 | 0.011 | 0.0016 | 2.5 × 10^-4 | 0 (under 7.5 × 10^-5) |
| answers to my other messages, 40,128 windows | 1 | 0.92 | 0.37 | 0.07 | 0.01 | 0.0012 | 2.2 × 10^-4 | 0 (under 7.5 × 10^-5) |
| bursts of random tones, 40,128 windows | 1 | 0.92 | 0.37 | 0.07 | 0.012 | 0.0016 | 2.5 × 10^-4 | 0 (under 7.5 × 10^-5) |
| expected: 1704 tries, each e^-x | 1 | 1 | 0.57 | 0.077 | 0.01 | 0.0014 | 1.9 × 10^-4 | 8.3 × 10^-8 |

<!-- end -->

* **Measured:** none in 160,416 windows. That proves under 1.9 × 10^-5 a window, no more.
* **Extrapolated, not measured:** up to 16 nats the counts follow the expected line within about 40 %, noise lying slightly above it. If they go on like that, 23.75 nats mean about 10^-7 a window: one false confirmation in ten million messages that did not arrive.
* The windows of noise share no sample. In the other three kinds neighbouring windows overlap by 12 %.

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

## 8. Slow fading: why C lies behind Python

At 1 Hz (walking) the first measurement put the C receiver 1.1 dB behind. The target is 0.5.

<!-- table slow -->

| Both runs at 1 Hz, 300 bursts a level | 22 | 24 | 26 | 28 | 30 | 90 %, dB-Hz | difference (95 %) |
|---|---:|---:|---:|---:|---:|---:|---:|
| C, as built | 35 % | 73 % | 85 % | 93 % | 96 % | 27.0 | **+0.7 dB** (+0.0 to +1.4) |
| Python | 37 % | 79 % | 90 % | 95 % | 96 % | 26.3 | – |

<!-- end -->

* **The 1.1 dB were partly chance.** In slow fading the curve is flat near 90 %: two bursts in a hundred move the threshold by half a dB. Two independent runs together give the figure above.
* **The rest is real, and the target is not shown to be met at 1 Hz.** Standing still, at 10 Hz and at 36 Hz it is.

The same bursts through both receivers, 200 a level, and what became of each:

<!-- table fades -->

|  | receiver | 90 %, dB-Hz | against Python (95 %) | decoded at the levels, % | given up in a fade, % | taken up at a wrong place, % | not found, % |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 Hz: 22, 24, 26, 28, 30 dB-Hz | C, as built | 26.9 | +0.47 (-0.13 to +1.06) | 32 / 76 / 86 / 92 / 97 | 19 / 3 / 2 / 0 / 0 | 24 / 10 / 11 / 6 / 2 | 12 / 4 / 0 / 0 / 0 |
| 1 Hz: 22, 24, 26, 28, 30 dB-Hz | C, evidence of absence x 2 | 26.7 | +0.31 (-0.29 to +0.89) | 40 / 79 / 87 / 92 / 97 | 0 / 0 / 0 / 0 / 0 | 24 / 10 / 11 / 6 / 2 | 12 / 4 / 0 / 0 / 0 |
| 1 Hz: 22, 24, 26, 28, 30 dB-Hz | C, closing word surer, 12 nats | 26.6 | +0.14 (-0.45 to +0.69) | 32 / 79 / 88 / 93 / 97 | 20 / 3 / 2 / 0 / 0 | 22 / 8 / 9 / 5 / 2 | 12 / 4 / 0 / 0 / 0 |
| 1 Hz: 22, 24, 26, 28, 30 dB-Hz | C, both | 26.4 | -0.04 (-0.62 to +0.55) | 40 / 82 / 89 / 94 / 97 | 0 / 0 / 0 / 0 / 0 | 22 / 8 / 9 / 5 / 2 | 12 / 4 / 0 / 0 / 0 |
| 1 Hz: 22, 24, 26, 28, 30 dB-Hz | Python | 26.4 | – | 35 / 79 / 90 / 94 / 96 | 0 / 0 / 0 / 0 / 0 | 26 / 13 / 9 / 6 / 4 | 12 / 2 / 0 / 0 / 0 |
| steady: 20.7, 21.3, 21.9 dB-Hz | C, as built | 21.4 | -0.23 (-0.41 to -0.06) | 35 / 86 / 98 | 0 / 0 / 0 | 2 / 1 / 0 | 4 / 0 / 0 |
| steady: 20.7, 21.3, 21.9 dB-Hz | C, evidence of absence x 2 | 21.4 | -0.23 (-0.41 to -0.06) | 35 / 86 / 98 | 0 / 0 / 0 | 2 / 1 / 0 | 4 / 0 / 0 |
| steady: 20.7, 21.3, 21.9 dB-Hz | C, closing word surer, 12 nats | 21.4 | -0.23 (-0.41 to -0.05) | 34 / 86 / 98 | 0 / 0 / 0 | 2 / 1 / 0 | 4 / 0 / 0 |
| steady: 20.7, 21.3, 21.9 dB-Hz | C, both | 21.4 | -0.23 (-0.41 to -0.05) | 34 / 86 / 98 | 0 / 0 / 0 | 2 / 1 / 0 | 4 / 0 / 0 |
| steady: 20.7, 21.3, 21.9 dB-Hz | Python | 21.6 | – | 39 / 81 / 94 | 0 / 0 / 0 | 5 / 4 / 2 | 1 / 0 / 0 |

<!-- end -->

* **Two limits in the finder explain most of it,** as far as 200 bursts a level can show. The C receiver decides while the burst is still coming in. In a deep fade it gives a burst up (19 % at 22 dB-Hz, 3 % at 24) that Python, with the whole recording before it, never gives up. And in a fade over the front it takes the closing word for seen a little too easily and starts at a wrong place.
* Doubling the evidence for giving up and asking 12 nats of the closing word closes the gap as far as this test can see (its interval is half a dB either way), and changes nothing standing still. **The price:** after a burst that breaks off, the receiver is deaf for about 2 s longer.

<!-- table fades_cut -->

| A burst breaks off: receiver | level, dB-Hz | searches again after, median | longest of 40 |
|---|---:|---:|---:|
| as built | 22 | 1.9 s | 2.7 s |
| as built | 30 | 1.6 s | 3.3 s |
| as built | 50 | 3.8 s | 4.8 s |
| with both limits changed | 22 | 4.0 s | 5.1 s |
| with both limits changed | 30 | 4.1 s | 5.3 s |
| with both limits changed | 50 | 6.0 s | 7.8 s |

<!-- end -->

**Not changed.** The receiver stays as it was measured everywhere else. The two numbers (`DROP`, `CLOSE` in `lrd_rx.c`) are a decision for the review; with them, false alarms and parity must be measured again.

## 9. What is shown, and what is assumed

| | Shown, and how | Assumed until a radio is measured |
|---|---|---|
| **Sensitivity** | thresholds of the compiled C code in dB-Hz: SIMULATION | that the radio's detector, filter and noise behave like the model. No dBm |
| **Detector** | cost of a stop at any width, of high-pass, AFC, gain errors: SIMULATION | which of them the DM-32UV has. **This alone can take the whole lead over LRD-L** |
| **Phase** | works with ±1 kHz, 1 Hz a second, 10 ppm, some phase noise: SIMULATION | that the oscillators of two real radios stay within that for 24 s |
| **Samples** | gaps with a known length cost little: SIMULATION | that none is lost without a word while everything else runs |
| **Transmitter** | the tones as 96 equal dibits each: HOST | that the chip sends them for 24 s with the right deviation; heat; duty cycle; how long keying takes |
| **Key** | pauses in the carrier cost 0.1 to 0.2 dB: SIMULATION | that the key can be read in a pause, or while sending |
| **Flash, RAM** | measured on the linked image: BUILD | nothing |
| **Stack** | every chain from the linked image: BUILD | that the tool sees every call. Marks on a radio decide |
| **Processor** | instructions counted: COUNTED; cycles between two bounds: ESTIMATE | wait states, interrupts, both receivers together. **S7's 30 % is open** |
| **Same results as on the computer** | sample for sample, 40 stretches: HOST | nothing |
| **Two tasks** | the service in one thread: HOST | its order of writing under the real scheduler |
| **False messages, false answers** | counted, with intervals: SIMULATION | that real interference is no worse than the seven kinds tried |
| **Beside M17** | 840 packets, none lost: SIMULATION with FP3.1's own modem | HD traffic between bursts; the real receiver after 24 s of its own transmission |
| **Other people's bursts** | occupancy and collisions: SIMULATION | how many there will be, how far apart the carriers lie |

**No line of this page is a hardware validation.**
