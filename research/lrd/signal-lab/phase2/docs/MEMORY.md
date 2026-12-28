<!-- SPDX-License-Identifier: MIT -->
# Memory of an LRD-M receiver in the DM32

BUILD and HOST. `native/lrdm.c` is a complete fixed-point receiver, from the discriminator's samples to the decoded bits. It was compiled with the firmware's own compiler (`csky-elf-gcc 14.2 -O2 -mcpu=ck803s`) and run on a computer. **It is not in any firmware and has never run on a radio.** Processor time is not measured.

## What there is

From LRD-S1 (`RESOURCE_BUDGET.md` at `4bd7113`) and the FP3.1 integration (`docs/fp31/lrd/RESOURCES.md` at `65a1c43`, read only), dedicated profile:

| | |
|---|---:|
| RAM up to the project's 85 % gate | **8,993 B** |
| `dmr` task, where a modem runs: stack left in the worst case | **696 B** of 2,048, of which the project keeps 676 as a floor: **20 B usable** |
| Flash up to the gate | 76,916 B |
| Pool that HD DATA holds only while a program uses it; could be lent, not proven | 7,912 B |
| `m17link-fp3-full` | 2,457 B RAM, 1,800 B flash: **no room for LRD-M** |

## What the receiver takes (real compiler, alignment included)

| Variant | Settings | RAM | Finder | Tracker | Decoder | Soft bits | Kept samples | Code and tables | Worst stack |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **30** | 30 ms tones, ±1100 Hz | **6,468** | 3,436 | 456 | 4,096 | 1,728 | 512 | 7,522 | 296 |
| 30-lean | traceback 64 instead of 96 | **5,444** | 3,436 | 456 | 3,072 | 1,728 | 512 | 7,504 | 296 |
| 30-K7 | the K = 7 code FP3.1 already has | 4,080 | 3,436 | 456 | 768 | 1,728 | 512 | 7,498 | 296 |
| **60** | 60 ms tones, ±1100 Hz | **7,536** | 6,492 | 896 | 4,096 | 1,728 | 912 | 7,530 | 408 |
| 60-lean | traceback 64 | 7,536 | 6,492 | 896 | 3,072 | 1,728 | 912 | 7,512 | 408 |
| 60-narrow | ±550 Hz, for trimmed radios, traceback 64 | 5,844 | 3,948 | 896 | 3,072 | 1,728 | 912 | 7,484 | 308 |

No static data besides: everything lives in one structure.

## What may share memory

| State | Finder | Soft bits | Tracker | Decoder | Kept samples |
|---|:-:|:-:|:-:|:-:|:-:|
| Searching | **live** | | | | live |
| Receiving a message | | **live** | **live** | | live |
| Decoding | | **live** | | **live** | live |

Checked in the source, not assumed: the change from searching to receiving copies the five numbers it needs out of the finder and only then clears the shared part (`decide()`); the tracker's last tone is taken before the decoder starts (`lrd_push()`); the decoder reads the soft bits and writes only its own part and the result, which lies outside the union. The tests feed the same samples in pieces of 1 to 700 and get the same messages, so no result depends on where a call ends.

So the peak is `max(finder, soft + max(tracker, decoder))`, and:

* with 60 ms tones **the finder** is the peak. A smaller decoder saves nothing there
* with 30 ms tones **soft bits and decoder** are the peak. A shorter traceback saves 1 KB

**The price of sharing: while a message is received nothing else is found.** Phase 1 counted 4 false openings an hour on noise, each up to 26 s of deafness: 104 s an hour, 2.9 %. On a channel with other people's LRD the radio follows them, 26 s each time.

## The whole mode, dedicated profile

| | 30 | 30-lean | 60 | 60-narrow |
|---|---:|---:|---:|---:|
| Receiver | 6,468 | 5,444 | 7,536 | 5,844 |
| Settings of the formats (could stay in flash) | 92 | 92 | 92 | 92 |
| Message out, 100 Hebrew characters in UTF-8, and its bits | 272 | 272 | 272 | 272 |
| Message in | 200 | 200 | 200 | 200 |
| Text model: work space (tables stay in flash) | 200 | 200 | 200 | 200 |
| Answer: tones to send; the finder looks for them | 80 | 80 | 80 | 80 |
| Exchange: timers, numbers, state | 100 | 100 | 100 | 100 |
| More stack for the modem task, so that its floor stays | 288 | 288 | 400 | 288 |
| **Sum** | **7,700** | **6,676** | **8,880** | **7,076** |
| Left of 8,993 | 1,293 | 2,317 | **113** | 1,917 |
| A second try added to the first (+1,728 for the kept soft bits) | does not fit | 589 left | does not fit | 189 left |
| Left when the receiver lives in the lent pool | 7,761 | 7,761 | 7,649 | 7,761 |

The first two lines are BUILD, the others are ESTIMATED by counting.

* Message in and message out are counted at the same time: a user writes while the radio listens. The receiver itself idles while the radio sends.
* **Stack:** the receiver needs 296 B (30 ms) or 408 B (60 ms) in the worst case, and only 20 B are above the project's floor. So the stack must grow, as counted above. The first version of this page missed that. A task of its own for the decoder would take 1 to 2 KB instead. Nothing in the receiver is recursive or of variable size. All this is static analysis, not a run-time figure.
* **Interrupts:** the copy of 256 samples every 32 ms is there today and stays. The receiver runs in the task and shares nothing with the interrupt but that ring. A task that comes 64 ms late loses samples; the receiver must then be restarted, never continued.
* **Compression:** the order-2 table is 31,208 B, order 1 is 5,252 B, both in flash. With code and receiver about 46 KB of 76.9 KB.
* **Worst case message:** 576 bits is the longest format the soft bits are sized for. A text that does not fit must be refused or split before sending.
* **K = 9 decoding** runs once, in the pause before the answer (0.3 s in the plan). Its time in the radio is ESTIMATED.

## Ways to need less

| | Saves | Costs |
|---|---:|---|
| Traceback 64 | 1,024 B (30 ms) | nothing seen, see below |
| Search ±550 Hz instead of ±1100 | 668 B (60 ms); with traceback 64 as well 1,692 B | both radios together within 1.2 ppm at 433 MHz: they must be trimmed |
| K = 7 code | 2,388 B (30 ms) | about 0.6 dB (phase 1, codes) |
| Share FP3.1's idle K = 7 work area (`m17hd_work_t`) | up to 2.7 KB | a dependency on production code; not tried |
| Longest message 448 bits instead of 576 | 384 B | fewer long texts |

## Is it still sensitive?

One burst through the simulated radio, carrier up to ±450 Hz off, drift and clocks of phase 1's hardware model, at the level where Python decodes roughly nine of ten:

<!-- table sense -->
<!-- end -->


## Verdict

**30 ms tones fit the dedicated profile, on paper with 1.3 KB to spare, and with 2.3 KB in the lean form.** 60 ms tones at full search do not fit in practice (0.1 KB left); with a narrower search they do. Lending the HD DATA pool would end the shortage, but then HD DATA and LRD exclude each other, and that has to be proven first. Nothing fits the full profile. What is missing: real cycles, the real stack at run time, and speech or display running beside it.
