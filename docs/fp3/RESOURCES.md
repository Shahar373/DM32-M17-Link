<!-- SPDX-License-Identifier: MIT -->
# FP3 HD laboratory: resources of the integrated image

Labels: **BUILD** measured in the linked image; **HOST** measured on this computer; **ESTIMATE** calculated, never measured on a radio.
The limit is 85 % of flash and RAM, as before. It was not raised. The earlier combined image was only a measurement; this one works.

## Flash and RAM (BUILD)

| Image | Flash | | RAM | |
|---|---:|---:|---:|---:|
| FP2.1 with the modem fix | 759,720 B | 84.31 % | 179,152 B | 84.72 % |
| `m17link-fp3-base`: the four savings | 710,828 B | 78.88 % | 173,320 B | 81.96 % |
| `m17link-fp3-hd-lab-ref`: transmitter locked | 701,884 B | 77.89 % | 172,376 B | 81.52 % |
| **`m17link-fp3-hd-lab`** | **737,028 B** | **81.79 %** | **173,616 B** | **82.11 %** |
| Limit | 765,952 B | 85 % | 179,737 B | 85 % |

- The savings reported by the resource study are reproduced exactly: **48,892 B of flash and 5,832 B of RAM**.
- All of HD (voice, data, raw interface, self-test with encoder, screens in two languages) costs **35,144 B of flash and 1,240 B of RAM**.
- Left under the limit: 28,924 B of flash and 6,121 B of RAM. A complete radio needs its transmit starts back: the lock saves 8,944 B, so about 19,980 B of flash would remain.

## Memory while it runs

| Block | Size | Who uses it | Checked |
|---|---:|---|---|
| Lent by the vocoder to an M17 session | 7,168 B | M17's receiver, HD voice, HD DATA's session part | fits, compile-time check |
| Codec 2's memory, lent to IMBE | – | HD voice (3,328 B on a 64-bit computer) | claims equal releases, guard words (HOST) |
| The shared block | 8,192 B | **one** of: Audio Test, HD DATA (4,944 B + mailbox 356 B), self-test (7,688 B); sizes on a 64-bit computer, smaller on the radio | one owner; later ones refused; 1,000 cycles and fuzz (HOST) |

Peak RAM equals static RAM: all of it is fixed at link time, and no HD code takes heap.

## Task stacks (BUILD, static analysis)

Free bytes in the worst case. The floor is what CI accepts.

| Task | Lab | Ref | Floor |
|---|---:|---:|---:|
| start | 672 | 676 | 664 |
| host | 1,252 | 1,252 | 1220 |
| input | 396 | 396 | 364 |
| radio | 712 | 716 | 704 |
| ui | 640 | 640 | 608 |
| audio | 1,620 | 1,620 | 1588 |
| dmr | 696 | 704 | 676 |
| dmrrf | 436 | 436 | 404 |
| gps | 988 | 988 | 956 |
| prvTimerTask | 532 | 532 | 500 |
| prvIdleTask | 120 | 120 | 88 |
| start-up | 1,544 | 1,544 | 1512 |
| irq | 1,496 | 1,496 | 1464 |

Every task fits. The analysis cannot see real nesting on the radio: step A5.

## Buffers in the modem SRAM

`CONFIG_M17LINK_COLD_RAM` moves nine buffers of ordinary tasks into the modem's SRAM, beside two of RadioFoundry's. `tools/fp3/modem_sram_check.py` reads the linked image ([result](data/modem_sram.json)); CI runs it.

| Question | Answer |
|---|---|
| Overlap with the codec's tables, the modem's PCM buffers or the crash log? | No (BUILD). 11,200 of 12,128 B used, 92.3 % |
| Alignment? | All 11 on four bytes (BUILD) |
| Used by an interrupt, the audio task or a modem task? | **No** (BUILD). Two families of indirect calls had to be read by hand; they are listed in the tool, and a new one fails the check |
| Used by several tasks? | Yes: log, storage sector, settings, CPS request, contact scan. As before the move: the code around them orders the access, and the move changes the address only |
| Zeroed at start-up? | Yes, by RadioFoundry's start-up code |
| Does the modem or the codec write there while it works? Is it fast enough? | **HARDWARE REQUIRED**, step A6. RadioFoundry tried this area with codec 047 only |

HD keeps nothing there: its buffers are all touched by the modem task or the audio task.

## Time

**No DM-32 time exists.** The numbers are instructions of the same C code on an emulated ARM soft-float processor, scaled with one reference (15 to 19 ns each), as in
[phase 1](../../research/m17link-hd-voice-data/RESOURCE_BUDGET.md). They count software division, which the DM-32 does in hardware, so divisions are too dear.
A step is 20 ms of signal. Tool: `tools/fp3/cost_proxy.py`, [all numbers](data/cost_proxy.json).

| Case | Average step | Longest step |
|---|---:|---:|
| noise, standard M17 only | 3.2–4.0 ms | 3.4–4.3 ms |
| noise, HD voice and data on | 4.1–5.2 ms | 4.2–5.3 ms |
| standard M17 call, M17 only | 3.9–4.9 ms | 6.7–8.4 ms |
| standard M17 call, HD on | 4.4–5.5 ms | 10.1–12.8 ms |
| HD voice call (with IMBE) | 7.2–9.1 ms | 19.4–24.6 ms |
| HD DATA, any rate | 3.6–4.6 ms | 14.7–18.6 ms |
| offline self-test, one step | 3.3–4.2 ms | 5.4–6.8 ms |

| Deadline | Has | Estimated need | |
|---|---:|---:|---|
| IMBE decoder, per 20 ms of speech | 20 ms | 2.1–2.7 ms | wide |
| IMBE encoder, per 20 ms (self-test only) | 20 ms | 2.5–3.2 ms | wide |
| Self-test, one step on the audio task | 20 ms | up to 5.4–6.8 ms | wide |
| Receive, per 32 ms block; the ring holds two blocks | 32 ms, once up to 64 ms | normally 6–15 ms; just after a call ends one block up to about 30–40 ms | **thin**: [K8](RISKS.md) |
| Raw frames on the serial line, 115,200 baud | 11,520 B/s | about 4,700 B/s | 41 % |

The radio measures the real times itself: `hd.*_us` and `hdt.*_us` in the debug link's `m17_rx` view, steps A4 and C1.
