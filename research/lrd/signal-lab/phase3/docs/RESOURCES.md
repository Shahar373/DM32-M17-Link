<!-- SPDX-License-Identifier: MIT -->
# What it costs in the radio

For FP3.1-S7. The same numbers for programs: [`results/resources.json`](../results/resources.json).

* **BUILD:** the prototype was compiled and linked into a throw-away copy of the `m17link-dedicated` tree (integration `65a1c43`) with the firmware's own compiler, flags and link-time optimisation. The image was never flashed and must not be.
* **COUNTED:** the compiled receiver was run instruction by instruction on a computer. It gives the same events, bits and tags as the host build, sample for sample.
* **ESTIMATE:** cycles, between two bounds for the CK803S. **No cycle, no stack depth and no load was measured on a radio.**

## Flash and static RAM (BUILD)

<!-- table build -->

| Added to `m17link-dedicated` | flash | static RAM | flash left to the 85 % line | RAM left to the 85 % line | every task's stack floor |
|---|---:|---:|---:|---:|---:|
| **K = 9, memory lent by the HD DATA pool** | +21,372 B | +544 B | 55,744 B | 8,457 B | kept, no task changed |
| K = 9, memory of its own | +21,368 B | +5,048 B | 55,748 B | 3,953 B | kept, no task changed |
| K = 7, lent | +21,228 B | +544 B | 55,888 B | 8,457 B | kept, no task changed |
| K = 7, own | +21,224 B | +3,872 B | 55,892 B | 5,129 B | kept, no task changed |
| K = 9 with 48 rows, own | +21,336 B | +4,536 B | 55,780 B | 4,465 B | kept, no task changed |
| K = 9 rate 1/2, own | +21,300 B | +4,600 B | 55,816 B | 4,401 B | kept, no task changed |
| **K = 9, 48 rows, four-bit soft values, own: proposed** | +21,576 B | +3,872 B | 55,540 B | 5,129 B | kept, no task changed |
| K = 9, lent, larger text model | +47,336 B | +544 B | 29,780 B | 8,457 B | kept, no task changed |
| K = 9, lent, receiver at -O2 | +22,952 B | +544 B | 54,164 B | 8,457 B | kept, no task changed |
| K = 9, lent, the hook compiled into its caller (a trial) | +21,360 B | +544 B | 55,756 B | 8,457 B | kept, no task changed |

<!-- end -->

* Everything is in it: receiver, sender, both codecs, text model, positions, transaction, the service, its two hooks. About 200 B of the RAM belong to the trial's own caller and go away. Not in it: the user interface, the switching of the transmitter, a place for received messages beyond the last one.
* The reference is the same tree without LRD, built the same way: 688,836 B flash and 170,736 B RAM. S7's official 689,036 B includes the version text, which a copy of the tree does not have.
* **Proposed: K = 9 with 48 rows and soft values packed to four bits before decoding, in memory of its own.** It needs no more RAM than K = 7 does, keeps most of K = 9's gain, and never touches HD DATA's block.
* K = 7 saves 140 to 350 B of flash and three quarters of the decoding time. It saves no RAM against the proposed layout.

**The 8,993 B up to the 85 % line are not LRD's to spend.** They are all the project has left for everything. With lent memory LRD takes about 6 % of them, the proposed layout 43 %, the first layout with its own memory 56 %. Whether LRD may have 3.9 KB for good is S7's and the owner's decision.

## Working memory, state by state (BUILD)

One structure, no heap, no static state. One state is live at a time; the parts of the others share its bytes.

<!-- table memory -->

| Bytes, real compiler | K = 9, 1/3 | **48 rows, four-bit: proposed** | 48 rows | K = 9, 1/2 | K = 7, 1/3 | K = 7, 1/2 |
|---|---:|---:|---:|---:|---:|---:|
| always: filters, ring, position, tag, result | 456 | 456 | 456 | 456 | 456 | 456 |
| + searching: finder | 2,732 | 2,732 | 2,732 | 2,732 | 2,732 | 2,732 |
| + receiving: soft bits and tracker | 1,792 | 1,792 | 1,792 | 1,344 | 1,792 | 1,344 |
| + decoding: soft bits and decoder | 3,908 | 2,724 | 3,396 | 3,460 | 1,988 | 1,412 |
| + waiting for the answer | 2,368 | 2,368 | 2,368 | 2,368 | 2,368 | 2,368 |
| **receiver, peak** | **4,364** | **3,188** | **3,852** | **3,916** | **3,188** | **3,188** |

<!-- end -->

The sender's 144 B stand beside the receiver, because an answer is prepared while the message is still in place: 4,508 B together (3,332 B in the preferred layout), aligned to 4.

| Who | When | May share with |
|---|---|---|
| finder | searching | everything below. Its result (place, carrier, noise) is copied out before the others are cleared |
| soft bits | from the first data tone to the end of decoding | nothing |
| tracker | receiving | decoder: the last tone is taken before the first trellis step |
| decoder | 9 blocks after the burst (288 ms) | tracker |
| answer | 0.5 to 3.5 s after an own burst | everything above |
| message and tag | from the end of decoding to the end of the next one, at least 9 s later | nothing: outside the shared part |

**Lending, the other way.** `m17l_pool` (7,912 B) belongs to HD DATA from the moment an M17 session opens with HD DATA wanted until it is not wanted any more. The first trial claims it with one more owner number. The rule that follows: **LRD or HD DATA reception, never both.** With 3.3 KB of its own LRD does not need that rule; who holds what and when is in [REVIEW_QUESTIONS](REVIEW_QUESTIONS.md#2-memory-for-hd-data-and-lrd-side-by-side).

Existing buffers nobody needs to double: the text while it is typed (the compose window's) and the list of received messages. Text is packed straight from UTF-8 into the burst and read back a character at a time, 28 B of state.

## Processor (COUNTED, ESTIMATE)

Blocks of 256 samples, one every 32 ms, 5.38 million cycles. "Load" is LRD's part alone; the ordinary modem beside it takes 8.5 % (S1).

<!-- table cost -->

| State | build | instructions a block, mean | worst | load, mean | load, worst block | worst block, ms of 32 | stack |
|---|---:|---:|---:|---:|---:|---:|---:|
| search | -Os | 353,750 | 422,490 | 7.8–12.8 % | 9.1–15.2 % | 4.9 | 224 B |
| data | -Os | 177,040 | 210,450 | 3.7–6.3 % | 4.4–7.5 % | 2.4 | 220 B |
| decoding | -Os | 426,710 | 453,840 | 8.9–13.8 % | 9.4–14.6 % | 4.7 | 156 B |
| answer | -Os | 342,300 | 367,680 | 7.7–12.6 % | 8.3–13.6 % | 4.4 | 184 B |
| search | -O2 | 313,550 | 375,140 | 6.6–10.5 % | 7.8–12.7 % | 4.1 | 236 B |
| data | -O2 | 158,910 | 188,470 | 3.3–5.4 % | 3.9–6.4 % | 2.1 | 228 B |
| decoding | -O2 | 385,840 | 410,520 | 8.2–12.5 % | 8.7–13.2 % | 4.2 | 156 B |
| answer | -O2 | 304,830 | 327,790 | 6.5–10.4 % | 7.0–11.2 % | 3.6 | 188 B |
| decoding (K = 7) | -Os | 120,950 | 130,610 | 2.6–4.1 % | 2.8–4.4 % | 1.4 | 156 B |

<!-- end -->

* **Deadline:** the worst block takes under 5 ms of its 32 by the upper estimate, ordinary modem and LRD together under 8 ms. Decoding is cut into pieces of 80 trellis steps so that it stays that way.
* **S7's gate** (finder and M17 modem together under 30 % in the busiest half): the estimate is 18 to 25 % on noise. **With HD DATA coming in at the same time it can be more than 30 %**: [REVIEW_QUESTIONS](REVIEW_QUESTIONS.md#both-at-once-the-processor). The gate itself wants a measurement on a radio, and there is none.
* An answer is sent 550 ms after the burst; decoding needs 288 ms of that.

<!-- table calls -->

| Radio task, once a message | what | instructions | ms, upper estimate | stack |
|---|---:|---:|---:|---:|
| `lrd_seal` | CRC over 424 bits | 7,367 | 0.08 | 32 B |
| `lrd_unseal` | CRC check, one peer | 7,319 | 0.08 | 28 B |
| `lrd_sequence` | the 144 tones of an answer | 104,309 | 1.18 | 388 B |
| `lrd_tag_find` | message number from the tag | 357,744 | 4.08 | 456 B |
| `lrd_tx_open` | a burst begins | 45,392 | 0.52 | 424 B |
| `lrd_tx_tone` | one tone (20 ms), the worst | 788 | 0.01 | 48 B |
| `lrd_text_put` | 57 Hebrew characters into 262 bits | 92,949 | 1.28 | 196 B |
| `lrd_text_next` | and back, all of them | 82,247 | 1.14 | 124 B |

<!-- end -->

## Stacks (BUILD)

* **`dmr` task:** 696 B were free, 696 B are free. The receiver needs 224 B below the hook, less than the ordinary modem's deepest call in the same place. The hook is a function of its own (`noinline`): an earlier form compiled into `rx_samples()` cost 12 of the 20 usable bytes. The final code would not, but nobody should have to rely on it.
* **`radio` task:** 816 B were free, 816 B are free, but only just: LRD's deepest chain ends 4 B above the task's own, because the trial calls it from a deep place. The product should call it from the task's main loop.
* Every chain, frame by frame: [REVIEW_QUESTIONS](REVIEW_QUESTIONS.md#4-the-stack-and-s1s-20-bytes).
* No task's worst case changed in any variant. S7's floors hold.
* **Interrupts:** LRD runs in none.

## What S7 should measure on a radio before believing this

1. Cycles of the hook in search, reception and decoding (the profiler's half-block time).
2. Stack marks of `dmr` and `radio` after a day.
3. That no block is dropped while the display, GPS and LRD are busy together.
