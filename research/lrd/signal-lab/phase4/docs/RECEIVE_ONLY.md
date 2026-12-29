<!-- SPDX-License-Identifier: MIT -->
# The receive-only prototype

An overlay for candidate 4 that lets LRD listen beside the ordinary modem. It cannot send: phase 3's sender is not linked in, and no function of the interface takes or gives anything for the air. No menu, no setting, no storage. **It has never run on a radio.**

Files: [`integration/`](../integration). Source of the bytes below: [receive.json](../results/receive.json).

| Build of `m17link-dedicated` | Flash | RAM | Added |
|---|---:|---:|---|
| Without LRD | 689,128 | 170,744 | – |
| **Receive only** | **706,772** | **174,344** | **+17,644 flash, +3,600 RAM** |
| … rests during HD DATA | 706,804 | 174,344 | +32 flash |
| … with time counters and their text | 707,228 | 174,480 | +456 flash, +136 RAM |
| … both | 707,260 | 174,480 | +488 flash, +136 RAM |

About 5.3 KB of the flash is the table for compressed text.

## Where it touches the firmware

Six files. Everything is behind `CONFIG_M17LINK_LRD_RX`, which no profile sets.

| File | Change |
|---|---|
| `Makefile`, `config/features.mk` | the switch, the folder `core/lrd` |
| `drivers/modem/hrc7000/hrc7000_air.c` | after the ordinary modem has had a block, a small function of its own gives the same block to LRD |
| `core/config.h`, `core/radio/radio_task.c` | one call in the radio task's loop |
| `core/m17hd/m17hd_view.c` | the time counters as text, only in a build with timing |

## The interface

[`lrd_port.h`](../integration/lrd_port.h) is all of it.

| Function | Called by | What it does |
|---|---|---|
| `lrd_port_samples(x, n, gap, t_us)` | modem's task | 256 samples at 8 kHz, read only; `gap`: the provider says samples are missing before them; `t_us`: time of the first |
| `lrd_port_on(bool)` | radio task | off after every start; works from the next block on |
| `lrd_port_peers(pairs, n)` | radio task | up to 8 pair numbers of 24 bits |
| `lrd_port_take(&msg)` | radio task | a new message, once |
| `lrd_port_stats()` | anybody | counters, one writer |

What it promises:

1. **The ordinary modem goes first and sees the same samples.** LRD only reads them.
2. **A gap is found even if nobody reports it**, from time stamps that jump by more than half a block. `blind` counts those.
3. **No lock, no waiting, no heap.** The modem's task alone touches the receiver. The radio task reads a finished message and finds out by a counter if a new one was written over it meanwhile.
4. **A repetition is shown once.**

What the caller must do: take messages at least once a second. The next burst cannot end sooner than 5 s after one.

[`lrd_run.c`](../integration/lrd_run.c) is the prototype's caller: one fixed test pair, the last message kept in RAM only. It is a stand-in, not a proposal.

## Tested

| Test | Result | Label |
|---|---|---|
| RadioFoundry's own test of `hrc7000_air.c`, its fuzz included, on the patched file | 13,416 checks, no failure, overlay off and on; LRD got 4,510 blocks, each the one the modem had just got, with the right time and gap | HOST |
| Ordinary receiver's whole output with LRD and without | identical in every run: 4,320 on this computer and 160 stretches of 24 s in the radio's machine code, strategies A, B and C together ([SCHEDULING](SCHEDULING.md)) | SIMULATION |
| The radio's machine code against the same code on this computer | same messages, same counters | HOST |
| Heard once, repeated, foreign pair, off in mid-message, gap told, gap not told | as specified | HOST |

"Ordinary receiver" means candidate 4's own files: soft modem, framer, M17 frames and packets, HD voice's receiver, HD DATA with its objects. Not in it: speech decoding, tasks that interrupt each other, the RF chip.
