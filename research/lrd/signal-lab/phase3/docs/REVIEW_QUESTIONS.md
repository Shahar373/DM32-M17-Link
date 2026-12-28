<!-- SPDX-License-Identifier: MIT -->
# Before the integration review: open questions and their answers

**SIMULATION, BUILD and COUNTED instructions. Nothing here was measured on a radio.** Levels are C/N0 in dB-Hz.

## 1. Saturation at ±300 kHz: why 3.1 to 3.9 dB in phase 2 and about 0.5 dB in phase 3

**Both figures are right. They answer different questions about different tones.** Phase 2's is the whole loss of long, weak single tones against an ideal IQ receiver. Phase 3's is what the stop alone adds to the level at which whole coded messages of 20 ms tones get through.

**The figure of phase 3 itself was too kind.** "About 0.5 dB" came from 40 bursts a level with different noise for every case. Measured on the same noise with and without the stop:

<!-- table saturation_paired -->
<!-- end -->

So the figure to use is **0.7 dB**. It replaces the 0.4 dB in the older table of faults. The last steps of the next table come from a smaller run (60 bursts a level) and agree with it within their error.

One thing changed at a time, from phase 2's figure to phase 3's:

<!-- table saturation_steps -->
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

**Yes, and it does not have to be a detector alone. The whole receiver fits into the memory that the search needs anyway: 3,188 B, all its own.** HD DATA's block is never touched, so nobody has to give way and nothing has to be claimed when a burst comes in.

How: the search needs 2,732 B whatever follows. Receiving needs less. Only decoding needed more, 1,176 B, because it held one byte a soft value beside its trellis. Packed to four bits before the first trellis step, and with 48 rows instead of 64, decoding fits, too.

* The price is the "against K = 9" column: well under a tenth of a dB, and it is there whether HD DATA is on or off.
* **A smaller detector does not pay.** For trimmed radios the search can look at ±450 Hz only and shrinks by 1,260 B, but the receiver behind it does not: soft values and decoder need 2,724 B. That memory would have to come from somewhere in the middle of a burst. The only place is HD DATA's block, held as long as HD DATA is on. The burst would be found and then lost.
* A narrow search hears no better. It only costs less time.
* **What is parallel and what is not:** memory and stack, yes, by compiler and linker. Hearing both: the LRD receiver runs behind the ordinary modem on the same samples and keeps nothing from it. Processor time is the open point, see below.
* One radio has one transmitter and one frequency. While it sends, it hears neither.

<!-- table detector -->
<!-- end -->

<!-- table detector_cost -->
<!-- end -->

### Is the small receiver as good as the one that all other pages measured?

Transactions, fading, faults and false alarms were measured with 64 rows and unpacked soft values. The proposed layout went through the cases that could tell them apart, on the same samples:

<!-- table tight_bursts -->
<!-- end -->

<!-- table tight_exchanges -->
<!-- end -->

Compiled for the radio's processor it gives the same results as on the computer, 40 stretches of 40.

### Both at once: the processor

<!-- table cpu_together -->
<!-- end -->

* LRD and HD DATA: **instructions counted** on the compiled code, cycles **estimated** between two bounds. The ordinary modem's 8.5 % is S1's estimate, on noise. While M17 or HD traffic comes in, the modem and the framer behind it do more than that. How much is not in this sum.
* **No deadline is in danger by this estimate:** the worst block needs less than half of its 32 ms.
* **S7's own limit is.** Finder and modem together should stay under 30 % in the busiest half. On noise the upper estimate keeps it. With HD DATA coming in at the same time it does not. The sum is pessimistic: worst block upon worst block at the slower bound. But nothing here proves that it is too pessimistic.
* Not in the sum either: interrupts, display, GPS, USB, and memory that slows down when two users want it.
* If a radio shows that it is too much: compile the search with `-O2` (a sixth less, 1.6 KB of flash), decode in smaller pieces (40 steps a block; it then takes twice as long), or let the search rest while HD DATA frames arrive. None of it is implemented except `-O2`.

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
<!-- end -->

These times assume that the transmitter may send without a pause for 11 to 24 s. **Heat, duty cycle and the key's reading during a burst are not known.** Pauses of 100 ms every 2.5 s cost 0.1 dB in the simulation.

## 6. False messages and false confirmations

**No false message and no false confirmation was seen in any experiment.** What that proves is only the upper end of an interval. Where nothing was seen, the table gives the one-sided 95 % bound; else the exact two-sided 95 % interval (Clopper-Pearson, Poisson for hours).

<!-- table statistics -->
<!-- end -->

How to read it:

* **"Taken for a burst" is not a false message.** The finder believed noise or another signal for a while and gave it up, or the checksum refused it. Nothing reaches the screen. The receiver is deaf for other bursts for that time.
* **Two corrections to what was said before.** A false confirmation can only happen in an exchange in which no answer was on the air, a message can only be shown twice where the ordinary try comes first. Earlier texts counted all exchanges. The table counts only those that could have failed.
* The rows for whole exchanges mix levels, plans and fading. They are a test of the program, not the chance of an error in one's own valley.

### The checksum

Zero in some hours says little about a chance of one in millions. So the checksum was given two hundred million wrong words directly, and each was tried against 65,536 pairs at once:

<!-- table statistics_words -->
<!-- end -->

* **A wrong word passes for one known pair with 6.0 × 10^-8, as a 24-bit checksum should.** With 8 known pairs: once in 2.1 million wrong words. The wrong words that the decoder really makes from noise behave the same.
* **How often a wrong word comes to the checksum** is the "taken for a burst" rate at most. One such word an hour, day and night, with 8 known pairs means one false message in about 240 years (calculated, not observed).
* **A correctly received message for another pair can never pass:** the pair is part of the checksum, and the same bits with another pair always give another value. No statistics needed.
* The pair number is **no authentication**. Whoever wants to can send a message that passes.

### The answer

An answer is believed when its evidence reaches 23.75 nats. No window ever came near. To see more than "zero in 160,000", the highest evidence of every window was kept and compared with what the design expects (24 places times 71 frequencies tried in each):

<!-- table statistics_answers -->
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
<!-- end -->

* **The 1.1 dB were partly chance.** In slow fading the curve is flat near 90 %: two bursts in a hundred move the threshold by half a dB. Two independent runs together give the figure above.
* **The rest is real, and the target is not shown to be met at 1 Hz.** Standing still, at 10 Hz and at 36 Hz it is.

The same bursts through both receivers, 200 a level, and what became of each:

<!-- table fades -->
<!-- end -->

* **Two limits in the finder explain most of it,** as far as 200 bursts a level can show. The C receiver decides while the burst is still coming in. In a deep fade it gives a burst up (19 % at 22 dB-Hz, 3 % at 24) that Python, with the whole recording before it, never gives up. And in a fade over the front it takes the closing word for seen a little too easily and starts at a wrong place.
* Doubling the evidence for giving up and asking 12 nats of the closing word closes the gap as far as this test can see (its interval is half a dB either way), and changes nothing standing still. **The price:** after a burst that breaks off, the receiver is deaf for about 2 s longer.

<!-- table fades_cut -->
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
