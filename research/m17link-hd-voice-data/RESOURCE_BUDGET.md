<!-- SPDX-License-Identifier: MIT -->
# Resource budget on the DM-32UV

| Label | Meaning |
|---|---|
| **measured** | sizes from a CK803S link with the project's compiler, or the FP2.1 build's own numbers |
| **proxy** | instructions counted on an emulated ARM soft-float processor. **Not DM32 time** |
| **estimate** | proxy scaled by one reference: c2fx took 5.7 / 14.7 ms per 20 ms on a radio (third-party figure), which gives 15 to 19 ns per proxy instruction |

## What FP2.1 leaves free (measured by its build)

> **Correction (Phase 2).** "Free" below is physical: up to the chip's limit. The approved planning limit is 85 % of each: 765,952 B of flash and 179,737 B
> of RAM. Under it FP2.1 has **6,268 B of flash and 585 B of RAM** left, so nothing of any size may be added to it without an approval or a removal. The
> measured cost of the integrated receiver is in [phase2/README.md](phase2/README.md).

| | Used | Limit | Free |
|---|---:|---:|---:|
| Flash | 759,684 | 901,120 | **141,436 B** |
| Static RAM | 179,152 | 211,456 | **32,304 B** |
| Audio task stack | 4,524 | 6,144 | **1,620 B** |
| Radio task stack | – | – | 716 B |
| UI / host task stack | – | – | 640 / 1,228 B |

## Codecs

Text and state measured, stack as noted, time per 20 ms of speech.

| Codec, direction | Flash, B | State, B | Stack, B | Proxy instructions | Estimate | Fits? |
|---|---:|---:|---:|---:|---:|---|
| Codec2 3200 (c2fx), encode | 16,080 | 6,456 | 924 | 383,998 | 5.7 ms (reference) | in FP2.1 |
| … decode | 12,906 | 5,804 | 800 | 772,773 | 14.7 ms (reference) | in FP2.1 |
| **IMBE 4400**, encode | 11,334 | 2,860 | 908 | 169,385 | 2.5–3.2 ms | **yes** |
| … decode | 14,134 | 3,448 | 920 | 142,394 | 2.1–2.7 ms | **yes** |
| **MBE 2400**, encode | 13,172 | 2,864 | 1,036 | 197,674 | 2.9–3.8 ms | **yes** |
| … decode | 14,548 | 3,440 | 748 | 143,863 | 2.1–2.7 ms | **yes** |
| AMR-NB, encode (4.75) | 85,220 | 3,098 + stack | 6,244 (proxy) | 523,530 | 7.8–9.9 ms | **no**: stack |
| … decode | 55,532 | 1,764 | 1,544 (proxy) | 120,489 | 1.8–2.3 ms | tight: 76 B of stack left |
| Speex 5.95, encode (complexity 1) | 67,184 both | 1,676 | 2,528 (proxy) | 473,543 | 7–9 ms | **no**: stack |
| … decode | – | 1,548 | 1,508 (proxy) | 87,456 | 1.3–1.7 ms | tight |
| Opus 6 kbit/s, encode (complexity 0) | 168,012 | 24,548 | 17,424 (proxy) | 462,219 | 7–9 ms | **no**: flash, RAM, stack |
| … decode | 96,108 | 17,800 | 4,524 (proxy) | 71,001 | 1–1.3 ms | **no**: stack, RAM |

The stack column for the last three is painted stack on ARM: a CK803S build will differ. AMR sizes include all eight rates and shared code; the encoder and decoder share about
half. A trimmed port with its work buffers moved into the shared codec workspace could fit, but that is a project of its own.

IMBE and MBE are cheaper than today's Codec2 in every column. That is the strongest technical argument for them.

## Decoder and buffers for HD LIVE

| Item | Flash | RAM | Time per 40 ms | Label |
|---|---:|---:|---|---|
| Viterbi K=5 (M17's), plain C | 462 B | 1,184 B with input | 66,550 instr., 1.0–1.3 ms | measured, proxy |
| **Viterbi K=7**, plain C | 470 B | 2,160 B with input | 195,185 instr., 2.9–3.7 ms | measured, proxy |
| Header, record, framing, golden vectors in C | 4–8 KB | under 1 KB | small | estimate, not written |
| IMBE both ways | about 25.5 KB, less what is shared | 3.4 KB, **reusing the Codec2 workspace**: the two never run together | see above | measured |

**HD LIVE receive, IMBE:** two codec frames 4.2–5.4 ms + Viterbi 2.9–3.7 ms = 7–9 ms per 40 ms, about 20 % of the processor, plus the soft modem's 8.5 %. Codec2 receive today: about 29 ms per
40 ms. **Transmit:** 5–6.4 ms plus coding. Deadlines are 20 ms per codec frame and 32 ms per receive interrupt. All **estimates**.

If a build already contains RadioFoundry's P25 voice, its MBE code is shared and the flash cost falls. FP2.1's exact overlap was not measured.

## HD DATA on the handheld (text and position only)

| Item | RAM | Label |
|---|---:|---|
| One block, 88 frames × 34 B, or simply one 1,024 B object | 1,024–2,992 B | calculated |
| Bitmap, session, 16 remembered objects | about 250 B | calculated |
| Code | 3–4 KB flash | estimate from APL's 2,410 B |

A 30 s IMBE message is 16.5 KB: half of all free RAM, gone at power-off. Not proposed.

## Which profile

| Option | Verdict |
|---|---|
| Normal FP2.x profile | no: it stays standard M17 |
| **Optional research profile** with IMBE + K=7 framing | **fits by calculation**: about 30–35 KB of 141 KB flash, 2–4 KB of 32 KB RAM |
| Gateway only (AMR, Speex, Opus) | yes: a Raspberry Pi 5 has ample capacity (not measured there) |

Before any firmware use: build it, run the stack gate, and time it on the radio. No number here replaces that.
