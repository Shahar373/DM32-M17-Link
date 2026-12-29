<!-- SPDX-License-Identifier: MIT -->
# Measuring the processor's load on a radio

The counters exist, compile, and are tested with a made-up clock. **No radio has run them. Doing so needs an image installed on a radio, and nobody has authorized that.**

## What is counted

Once per block, in the modem's task, with the microsecond clock the firmware uses for `hd.modem_us`.

| Key in the debug link's section `m17_rx` | Meaning |
|---|---|
| `lrd.blocks=a,b,c,d` | given to LRD, rested, gaps, gaps nobody reported |
| `lrd.bursts=a,b,c,d` | begun, read, given up, missed |
| `lrd.off_us`, `search_us`, `data_us`, `decode_us` `=n,sum,max` | LRD's time by its state before the block |
| `lrd.both_us=sum,max` | ordinary modem and LRD together |
| `lrd.hist=` 32 numbers | blocks by the time of both together, one place per millisecond, the last for 31 ms and more |

Cost: 456 bytes of flash, 136 of RAM, 12 of the `dmr` task's stack on a path with 1,460 free. Two readings of the clock are added to each block. Only a build with `CONFIG_M17LINK_LRD_TIMES` has any of it. LRD's lines come first in the reply, because a full reply loses its last lines: in such a build some of the `hd.` and `hdd.` lines may be missing, and `truncated=1` says so.

## The run

1. Start the radio and enter the M17 session. Wait a minute.
2. Save the section `m17_rx` as `BEFORE.txt`.
3. Leave the radio alone for 5 to 25 minutes. A place of the histogram ends at 65,535, after about 35 minutes.
4. Save it again as `AFTER.txt`.
5. `python experiments/lrd_times.py BEFORE.txt AFTER.txt`, or `CHECK_LOAD.bat` in the [Windows package](../windows-lab/README.md).

The tool says "cannot say" when the radio was restarted in between, the reply was cut, or a counter is full. It judges three things apart: the mean, the longest block against 30 % (gate G3 as written), and the longest block against its 32 ms.

| Run | On the air | Why |
|---|---|---|
| 1 | nothing, LRD off | the ordinary modem alone. Compare with RadioFoundry's 8.5 % |
| 2 | nothing, LRD on | the search, where a radio spends its time |
| 3 | HD DATA texts, close together | the longest blocks |
| 4 | M17 voice, speaker on, both codec modes | the risk that a speech frame comes late: also watch the voice counters `hd.underruns` or the M17 ones |
| 5 | an LRD burst | data and decoding. Needs somebody who sends one, so it comes last |

## Reading it with care

- **The time includes interruptions** by interrupts and by the transmitter's task. That is right for a deadline and too high for a load. Speech decoding has the modem task's priority on this platform (5), so in run 4 the two may take turns and a block looks longer than its work.
- "Longest" counts from the radio's start, not from `BEFORE`. One odd block at the start stays there: read the histogram.
- The clock runs in microseconds. One block's error is a few of them.
- The counters are written by one task and read by another without a lock. A reading can fall in the middle of a block; over minutes it does not matter. If the sums disagree by one block, the tool refuses, and one reads again.
- To compare with the estimate: the anchored figures of [SCHEDULING](SCHEDULING.md), about 12 % for run 1 and 20.5 % for run 2.
