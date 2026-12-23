<!-- SPDX-License-Identifier: MIT -->
# FP3 HD laboratory: resources of the integrated image

Labels: **BUILD** measured in the linked image; **HOST** measured on this computer; **ESTIMATE** calculated, never measured on a radio.
The limit is 85 % of flash and RAM, as before. It was not raised. The earlier combined image was only a measurement; this one works.

## Flash and RAM (BUILD)

| Image | Flash | | RAM | |
|---|---:|---:|---:|---:|
| FP2.1 with the modem fix | 759,720 B | 84.31 % | 179,152 B | 84.72 % |
| `m17link-fp3-base`: the four savings | 710,828 B | 78.88 % | 173,320 B | 81.96 % |
| `m17link-fp3-hd-lab-ref`: transmitter locked | @REF_F@ B | @REF_FP@ % | @REF_R@ B | @REF_RP@ % |
| **`m17link-fp3-hd-lab`** | **@LAB_F@ B** | **@LAB_FP@ %** | **@LAB_R@ B** | **@LAB_RP@ %** |
| Limit | 765,952 B | 85 % | 179,737 B | 85 % |

- The savings reported by the resource study are reproduced exactly: **48,892 B of flash and 5,832 B of RAM**.
- All of HD (voice, data, raw interface, self-test with encoder, screens in two languages) costs **@HD_F@ B of flash and @HD_R@ B of RAM**.
- Left under the limit: @FREE_F@ B of flash and @FREE_R@ B of RAM. A complete radio needs its transmit starts back: the lock saves @LOCK_F@ B, so about @FULL_F@ B of flash would remain.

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
@STACKS@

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
@COST@

| Deadline | Has | Estimated need | |
|---|---:|---:|---|
| IMBE decoder, per 20 ms of speech | 20 ms | 2.1–2.7 ms | wide |
| IMBE encoder, per 20 ms (self-test only) | 20 ms | 2.5–3.2 ms | wide |
| Self-test, one step on the audio task | 20 ms | up to 5.4–6.8 ms | wide |
| Receive, per 32 ms block; the ring holds two blocks | 32 ms, once up to 64 ms | normally 6–15 ms; just after a call ends one block up to about 30–40 ms | **thin**: [K8](RISKS.md) |
| Raw frames on the serial line, 115,200 baud | 11,520 B/s | about 4,700 B/s | 41 % |

The radio measures the real times itself: `hd.*_us` and `hdt.*_us` in the debug link's `m17_rx` view, steps A4 and C1.
