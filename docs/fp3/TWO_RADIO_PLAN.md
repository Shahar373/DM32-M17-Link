<!-- SPDX-License-Identifier: MIT -->
# Two DM-32: acceptance plan for `m17link-fp3-full`

**NOT APPROVED, NOT RUN.** The owner is present and approves every stage separately, in writing. Stop at the first failure. The [receive plan](HARDWARE_PLAN.md) stays valid; its stage A comes first.

## Before anything

| # | Gate |
|---|---|
| G1 | IMBE review allows the test, and this emission (4FSK, 12.5 kHz channel, not M17) is allowed where it is used, or everything stays in dummy loads |
| G2 | Both radios: full backup, recovery tried ([RECOVERY](../hardware/RECOVERY.md)). If in doubt, only radio A gets new firmware until stage 2 is done |
| G3 | Image built twice from the approved commit; equal SHA-256, written down; `stack_gate`, `modem_sram_check` pass |
| G4 | Dummy load on each radio. Between the radios at least 60 dB of attenuation; the RSP1B behind its own attenuator, input level checked first |
| G5 | Lowest power, time-out timer 60 s, one permitted frequency written on the sheet |

Record for each step: date, both SHA-256, frequency, attenuation, result, and the numbers from **HD status** or `view m17_rx`. Label: HARDWARE.

## Stage 1: no transmission (radio A, TX inhibit on)

| # | Do | Pass |
|---|---|---|
| 1.1 | Start ten times; RSP1B watches | no carrier; mode "Standard M17"; menus right in both languages |
| 1.2 | HD self-test three times | passes, encoder and decoder steps under 10 ms |
| 1.3 | PTT, message, report, computer burst | all refused, no carrier |
| 1.4 | Change modes 50 times, plug and pull the cable 20 times | no carrier, no reset |
| 1.5 | Modem SRAM, step A6 of the receive plan | no difference in CPS data. **If it fails, stop:** risk R4 |

## Stage 2: standard M17, A to B and back (**approval T-A**)

| # | Do | Pass |
|---|---|---|
| 2.1 | PTT 1 s, then 10 s; RSP1B | carrier only while pressed; same bandwidth and deviation as FP2.1 |
| 2.2 | Codec 2 3200 and 1600, 10 calls each way | clear speech, callsign, clean end |
| 2.3 | 20 messages each way with receipts, 5 in Hebrew | delivered once each |
| 2.4 | Position, telemetry, GWS1 | as FP2.1 |
| 2.5 | Time-out timer; TX inhibit; receive-only channel | carrier ends; nothing keys |
| 2.6 | With an FP2.1 radio or another M17 station | both ways |

## Stage 3: HD LIVE (**approval T-B**)

| # | Do | Pass |
|---|---|---|
| 3.1 | One 1 s call into the dummy load; RSP1B | spectrum within the channel's mask, symbol levels as M17's |
| 3.2 | 10 calls of 10 s each way | clear speech, callsign, clean end; **late = 0**, longest encoder step under 10 ms |
| 3.3 | One call up to the time-out timer | ends by itself, B hears a clean end |
| 3.4 | B switches on in the middle of a call | speech within 1 s, callsign follows |
| 3.5 | Two people say 20 sentences, Codec 2 and IMBE | written down, no pass mark |
| 3.6 | 1 dB steps down to loss; RSP1B records | radio within 2 dB of the simulation |

## Stage 4: HD DATA (**approval T-C**; answers are transmissions nobody pressed a key for)

| # | Do | Pass |
|---|---|---|
| 4.1 | Receipts **off** on B: A sends a text | B shows it, B never keys, A says "not confirmed" |
| 4.2 | Receipts on: 20 texts each way, 10 in Hebrew; position; telemetry | delivered once each |
| 4.3 | Attenuation where about 10 % of frames are lost, 50 texts | no wrong or double message, no "delivered" that is not on the other screen |
| 4.4 | B switched off during a transfer; A changes channel; A stops it | A says "not confirmed" or "not sent", never sends again by itself |
| 4.5 | PTT during a transfer | voice goes first |

## Stage 5: a computer sends (**approval T-D**; only when the Gateway's own tests pass)

| # | Do | Pass |
|---|---|---|
| 5.1 | A burst without permission; with TX inhibit; in standard M17 | refused, right reason, no carrier |
| 5.2 | Permission given on the radio's keys; one text | delivered |
| 5.3 | Pull the cable while a burst waits, and while one is on air | carrier ends within 0.2 s; nothing keys after reconnecting |
| 5.4 | File of 10 kB, computer to computer | same SHA-256 |
| 5.5 | DATA ONLY from a computer to radio B | text shown, one receipt if allowed |
| 5.6 | HD LIVE to the computer, no transmission by the computer: ten calls of 30 s | no lost unit; the PTT works after every call; the line never latches |
| 5.7 | HD LIVE from the computer, 30 s; press PTT in the middle; switch TX inhibit on in the middle | the call ends within 1 s of the PTT and at once with TX inhibit; the PTT works afterwards |
| 5.8 | Pull the cable, and stop the program, in the middle of a call each way | carrier ends within 0.7 s; nothing keys after reconnecting; the PTT works |
| 5.9 | Abort and disarm while an M17 packet waits for a busy channel; start a second program within 30 s | nothing goes out; the second program has no permission |

## Stage 6: on air (**approval T-E**)

Short, supervised, lowest useful power, a permitted frequency, identification as the rules require. The owner decides whether it happens.

## Afterwards

Put the previous images back, compare SHA-256 and settings with the backup, file the logs. Only then change "SIM" to HARDWARE in [FULL.md](FULL.md).
