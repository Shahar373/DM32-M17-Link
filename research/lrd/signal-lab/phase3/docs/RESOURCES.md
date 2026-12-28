<!-- SPDX-License-Identifier: MIT -->
# What it costs in the radio

For FP3.1-S7. The same numbers for programs: [`results/resources.json`](../results/resources.json).

* **BUILD:** the prototype was compiled and linked into a throw-away copy of the `m17link-dedicated` tree (integration `65a1c43`) with the firmware's own compiler, flags and link-time optimisation. The image was never flashed and must not be.
* **COUNTED:** the compiled receiver was run instruction by instruction on a computer. It gives the same events, bits and tags as the host build, sample for sample.
* **ESTIMATE:** cycles, between two bounds for the CK803S. **No cycle, no stack depth and no load was measured on a radio.**

## Flash and static RAM (BUILD)

<!-- table build -->

<!-- end -->

* Everything is in it: receiver, sender, both codecs, text model, positions, transaction, the service, its two hooks. About 200 B of the RAM belong to the trial's own caller and go away. Not in it: the user interface, the switching of the transmitter, a place for received messages beyond the last one.
* The reference is the same tree without LRD, built the same way: 688,836 B flash and 170,736 B RAM. S7's official 689,036 B includes the version text, which a copy of the tree does not have.
* K = 7 saves nothing in flash and nothing in RAM when the memory is lent. It saves about 1.2 KB when the memory is LRD's own.

**The 8,993 B up to the 85 % line are not LRD's to spend.** They are all the project has left for everything. With lent memory LRD takes under 5 % of them, with its own about half.

## Working memory, state by state (BUILD)

One structure, no heap, no static state. One state is live at a time; the parts of the others share its bytes.

<!-- table memory -->

<!-- end -->

The sender's 144 B stand beside the receiver, because an answer is prepared while the message is still in place: 4,504 B together, aligned to 4.

| Who | When | May share with |
|---|---|---|
| finder | searching | everything below. Its result (place, carrier, noise) is copied out before the others are cleared |
| soft bits | from the first data tone to the end of decoding | nothing |
| tracker | receiving | decoder: the last tone is taken before the first trellis step |
| decoder | 9 blocks after the burst (288 ms) | tracker |
| answer | 0.5 to 3.5 s after an own burst | everything above |
| message and tag | from the end of decoding to the end of the next one, at least 9 s later | nothing: outside the shared part |

**Lending.** `m17l_pool` (7,912 B) belongs to HD DATA's receiver only while a program uses it. The trial claims it with one more owner number. The rule that follows: **LRD or HD DATA reception, never both.** Text and positions over ordinary M17Link do not use the pool. S7 must decide who gives way.

Existing buffers nobody needs to double: the text while it is typed (the compose window's) and the list of received messages. Text is packed straight from UTF-8 into the burst and read back a character at a time, 28 B of state.

## Processor (COUNTED, ESTIMATE)

Blocks of 256 samples, one every 32 ms, 5.38 million cycles. "Load" is LRD's part alone; the ordinary modem beside it takes 8.5 % (S1).

<!-- table cost -->

<!-- end -->

* **Deadline:** the worst block takes under 5 ms of its 32 by the upper estimate, ordinary modem and LRD together under 8 ms. Decoding is cut into pieces of 80 trellis steps so that it stays that way.
* **S7's gate** (finder and M17 modem together under 30 % in the busiest half): the estimate is 18 to 24 %. The gate itself wants a measurement on a radio, and there is none.
* An answer is sent 550 ms after the burst; decoding needs 288 ms of that.

<!-- table calls -->

<!-- end -->

## Stacks (BUILD)

* **`dmr` task:** 696 B were free, 696 B are free. The receiver needs 224 B below the hook, less than the ordinary modem's deepest call in the same place. That holds only because the hook is a function of its own (`noinline`): written straight into `rx_samples()` it cost 12 of the 20 usable bytes.
* **`radio` task:** 816 B were free, 816 B are free. LRD's deepest call there is 456 B, less than what the task already does.
* No task's worst case changed in any variant. S7's floors hold.
* **Interrupts:** LRD runs in none.

## What S7 should measure on a radio before believing this

1. Cycles of the hook in search, reception and decoding (the profiler's half-block time).
2. Stack marks of `dmr` and `radio` after a day.
3. That no block is dropped while the display, GPS and LRD are busy together.
