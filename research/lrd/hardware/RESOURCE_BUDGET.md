<!-- SPDX-License-Identifier: MIT -->
# Resource budget

**Measured** = from an image built here at the baseline, or from the prototype compiled with the firmware's compiler. **Estimated** = counted or derived. Nothing ran on a radio.

## Memory (measured)

| | `m17link-fp3-full` | `m17link-dedicated` |
|---|---|---|
| Flash used of 901,120 B | 764,152 (84.8 %) | 689,036 (76.5 %) |
| Flash left to the project's 85 % gate | **1,800** | **76,916** |
| Flash left in the chip's region | 136,968 | 212,084 |
| Static RAM used of 211,456 B, 32 KB RTOS heap included | 177,280 (83.8 %) | 170,736 (80.7 %) |
| RAM left to the 85 % gate | **2,457** | **9,001** |
| Modem SRAM (`MODEM_BSS`, 12,128 B) left | 928 | 928 |

So a slow mode belongs in the dedicated profile. `fp3-full` has no room for one.

**Task stacks** (measured by the tree's static `stack-check`, bytes left in the worst case, full / dedicated): `dmr`, which runs the soft modem, **696 / 696** of 2,048; `dmrrf` 436 / 436; `radio` **712 / 816** (corrected 2026-12-28 after S7's comparison and a new build here; this page first said 512 and 968 / 1,064, which could not be reproduced);
`ui` 636 / 1,148; `host` 1,252 / 1,256; `gps` 988 / 1,004; `audio` 1,620 / 1,620; interrupts 1,496 / 1,496 of 2,048. The checker counts functions it cannot follow as 64 B each, and it is not a run-time figure.
A detector may add at most a few hundred bytes to `dmr`; its buffers must be static.

## Processor

C-SKY CK803S at 168 MHz, no FPU, 32 x 32 multiply in one instruction. The 64-bit accumulator is not saved over a task switch, so only listed codec files may use it. No DMA on this path.

| Fact | Value | Class |
|---|---|---|
| Receive deadline | one half of 256 samples every 32 ms = 5.38 M cycles; the ring holds two | source |
| Interrupt work per half | copy 256 samples | source |
| Soft modem on noise | 8.5 % | upstream bench (P25 profile) |
| Upstream's own limit for a modem | 15 % average, 30 % in the busiest half | air-interface.md |
| Task that runs it | `dmr`, priority one below the top; audio 5, radio 4, host 3, UI 1 | source |

## A slow-mode detector (`native/lrdet.c`)

Prototype: phase rebuilt in 32 bits, `exp(jφ)` from a table, halved rate, a 128-point transform of the last symbol every quarter symbol, a 16-symbol pattern tried at 65 carrier offsets (±1 kHz).

| | 4 spectra a symbol | 2 spectra a symbol | Class |
|---|---|---|---|
| Code and table | 1.7 KB | 1.7 KB | measured, `-O2` |
| State | 6.6 KB | 3.9 KB | measured |
| Stack | under 0.15 KB | same | measured |
| Instructions a spectrum | about 27,000 | same | counted in the disassembly |
| CPU at 80 symbols/s | **6 to 11 %** | 3 to 6 % | ESTIMATED at 1.2 to 2 cycles an instruction |
| CPU at 50 symbols/s | 4 to 7 % | 2 to 4 % | ESTIMATED |
| Detection, against ideal arithmetic | the C code is the one simulated: 16 bits suffice | same | HOST |

A whole receiver (demodulator, soft values for 1,000 coded bits, a decoder sharing the K = 7 Viterbi already there, framing) is ESTIMATED at 8 to 15 KB of flash and 2 to 5 KB of RAM on top.
Receiving data after sync costs less CPU than searching: 4 tones a symbol instead of 128 bins.

| Question | Answer |
|---|---|
| Several detectors at once? | M17 plus **one** slow detector fits on paper (about 15 to 20 % together). Two with 2 spectra a symbol also fit the CPU, but their 7.8 KB leaves about 1 KB of RAM. So at most two, better one |
| Continuous monitoring? | yes in CPU; the radio must stay in its digital set-up, as it does for M17 today |
| Filter banks? | yes, as the transform above |
| Soft combining, incremental redundancy? | 1 byte a coded bit: 1,000 bits x 1 buffer is 1 KB. One message at a time |
| More FEC decoders? | reuse the K = 7 decoder; its work area exists (`m17hd_work_t`) and is idle in a data call |
| Fixed-point DSP? | shown |

## Not known

Real cycles an instruction from flash; the worst half with speech, display and USB running; free heap at run time. All three are one bench session with the existing `rx_load`, `m17_stack` and heap views.
