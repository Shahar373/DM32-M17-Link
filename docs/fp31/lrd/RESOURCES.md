<!-- SPDX-License-Identifier: MIT -->
# LRD: the real resource budget

S7, 2026-12-28. **BUILD**: images and `stack-check` built here with the pinned compiler. No timing, heap or stack value was measured on a radio.

## Today

Region: flash 901,120 B, static RAM with RTOS heap 211,456 B. "Line" is the project's own 85 % (765,952 and 179,737 B), enforced by the profile build. It is a policy; the linker's limit is the region.

| Image | Flash | to the line | RAM | to the line |
|---|---|---|---|---|
| `m17link-dedicated`, candidate 3 | 689,036 | 76,916 | 170,736 | **9,001** |
| `m17link-dedicated` with S3's correction of S8-74 (`27d6167d`, not merged) | 689,124 | 76,828 | 170,744 | **8,993** |
| `m17link-engineering`, same correction | 714,160 | 51,792 | about 172,230 | about 7,500 |
| `m17link-fp3-full` | 764,152 | **1,800** | 177,280 | **2,457** |

So "about 9 KB" is still right for the dedicated profile. Below the line there are 40,712 B more that no program uses. They are the reserve that the 85 % rule protects; using them is the owner's decision, not a way around the gate.

**Modem SRAM** (12,128 B): 11,200 used, 928 free. Only cold buffers of a task may go there; ST-02 is open.

**Stacks**, bytes free in the worst static case, dedicated: start 680, host 1,256, input 396, radio 816, ui 1,148, audio 1,620, **dmr 696**, **dmrrf 436**, gps 1,004, timer 532, idle 120, interrupts 1,496.
`dmr`, which runs the modem, is 20 B above its project floor (676): a finder there must use static memory only. An FEC decoder needs another task's time, or a task of its own with 1 to 2 KB of stack, which no research figure counts.
LRD-S1's page has other figures for `dmr` (512) and `radio` (1,064); S7 could not reproduce them with these images.

**Heap:** 32 KB inside the RAM figure; 6,776 B free once at rest on radio B (owner's report). No low-water mark. LRD must not allocate.

**Receive path:** no DMA. The chip fills two halves of 256 samples; an interrupt copies one every 32 ms, and the `dmr` task has to be done before the next. Processor load is only estimated: M17 modem 8.5 % on noise, finder 3 to 11 %. The first timing on a radio is part of gate G3.

## Against the proposal

| | Flash | RAM |
|---|---|---|
| LRD-S2, radio-sized receiver, parts taking turns | 46.9 KB (31.3 KB is the text model); 21 KB with the small model | 8,684 B |
| LRD-S1, detector prototype | 1,770 B (S7's own compilation) | 3.9 or 6.6 KB |
| LRD-S1, rest of a receiver (ESTIMATED) | 8 to 15 KB | 2 to 5 KB |
| **Not counted by either** (S7, ESTIMATED): message, answer and repeat tables, session state, screens | 5 to 10 KB | 0.7 to 1 KB |
| Not counted: stack for a decoder task, if it needs one | – | 1 to 2 KB |

- **Flash fits**, with the large text model too: about 20 to 25 KB would remain to the line.
- **RAM alone does not:** 8,993 − 8,684 = **309 B**, less than the parts nobody counted.
- Two tries with soft combining (10.4 KB) or both tone lengths at once (+3.6 KB) do not fit alone either.

## What may be shared, and what may not

Sharing is allowed only where two users can be shown never to be alive together. SOURCE, dedicated profile:

| Memory | Bytes | Users now | With LRD listening | Verdict |
|---|---|---|---|---|
| `m17l_pool` | 7,912 | HD DATA session (7,908), only while a program wants HD DATA. One owner at a time, a second claim gets nothing, wiped on return | exclusive, **if** the radio refuses HD DATA while LRD listens and the reverse | **candidate** |
| Vocoder's lent block | 7,168 | M17 engine 3,744 + HD receive session 3,308, whenever an M17 channel is tuned | always taken | no |
| `codec_mem` | 7,896 | M17 and HD voice, at any moment a call starts | needed for parallel voice | no |
| M17/HD Viterbi work (K = 7) | 180 | modem task | usable with a K = 7 code only, in the same task | small, only for LRD-S1's code |
| Messenger's `app` | 8,124 | always | – | no |
| Frame buffer | 34,100 | display | – | no |
| Modem SRAM | 928 free | – | cold tables only | minor |

With the pool lent, 8,684 B need **772 B of new RAM** instead of 8,684, and about 8,200 B remain to the line. The parts nobody counted fit, and so would two tries (about 6.4 KB left before the uncounted parts).

**The tradeoff, exactly:** a radio that listens for LRD does not receive HD DATA; a program that asks for HD DATA is refused with a reason, or ends the LRD search. HD voice, M17 voice, texts and positions are not affected. No feature is removed.
**To prove before use** (S3): the pool's claim on every path into and out of HD DATA, the audio test, loss of the cable and restart, with a host test that tries both claims in every order.

Conclusion: the budget is **credible with the pool shared and one tone length at a time, not credible as an addition**. All figures of the research are for Python or a prototype in C, not for a receiver in this firmware.
