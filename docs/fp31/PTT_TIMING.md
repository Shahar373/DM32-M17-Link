<!-- SPDX-License-Identifier: MIT -->
# Local PTT while a computer transmits: what "0.7 s" meant, and what is known

S7, 2026-12-25. Evidence: **SIMULATION** (the firmware's own radio core, modem queue, PTT driver and serial code, on a made-up line and clock)
and **SOURCE**. HARDWARE: none. Tests: [`tests/fp31_timing`](../../tests/fp31_timing/test_ptt_timing.py).

## The answer

- **The figure was not a reaction time.** During a computer's transmission the radio does not see its PTT at all. The key grounds the line that also
  carries the computer's data, so the radio runs out of audio and the call dies of hunger. "0.7 s" was an estimate of how long that takes.
- **It was too low.** It counted the audio held in the radio and the 400 ms gap limit, and left out the modem's queue and the end of the call (about
  190 ms). Simulated: **0.9 to 1.1 s** for a call that runs 3 to 8 units ahead, up to 1.8 s with 24 units ahead.
- **The end of the call does not mean that the operator is on the air.** A key held all through may not be taken at all: the operator may have to
  **release and press again**.
- **A packet or an HD DATA burst is not stopped**: it is sent to its end.
- What always works during a computer's transmission by design: TX inhibit in the menu, the computer's own stop, the 10 s limit, the time-out timer.

**No program or document may promise immediate local PTT priority on this cable.**

## Timeline: the key goes down in the middle of a computer's HD LIVE call

Simulated, program 3 units ahead (7 to 8 held in the radio).

```
 ms      0        ~290                    ~690        ~880                      ?
 key     ▼ down ───────────────────────────────────────────── still held ─────── release ▲ ▼ press
 line    grounded: no byte from the computer reaches the radio
 radio   │ plays what it holds │ silence filled in  │ modem  │ carrier │
         │ 40 ms × units held  │ up to 400 ms       │ queue, │ off     │ the held key is taken   │ new press taken
         │                     │                    │ end    │         │ only sometimes (below)  │ after 30 to 88 ms
 told    nothing: no event and no light says that the key was not accepted
 speech  ✗ not sent ─────────────────────────────────────────────────── ✗ ─────────────────────── ✓ the first ≤ 60 ms clipped
```

`time until the carrier ends ≈ 40 ms × units held + 400 ms + about 190 ms`

| What the computer sends | Held in the radio | Carrier ends after the key (SIMULATION) |
|---|---|---|
| HD LIVE, 3 units ahead | 7–8 | 870–930 ms |
| HD LIVE, 8 ahead (the gateway, for a recording) | 12–13 | 1,050–1,110 ms |
| HD LIVE, 16 ahead · 24 ahead | – | 1,380–1,440 · 1,710–1,770 ms |
| M17 voice stream from the computer | 4 frames, 80 ms watchdog | 270–300 ms |
| M17 packet, 750 bytes | all of it | never cut: 1,320 ms, its full length |
| HD DATA burst | all of it | never cut: example 870 ms, up to 2.6 s |

## The parts, one by one

| Part | Value | Evidence | In hardware |
|---|---|---|---|
| **Detection of the key, line quiet** | 30–39 ms: 20 ms low, a 10 ms scan, two equal scans | SIMULATION | contact bounce adds to it |
| Detection, computer polls the radio | 30–88 ms. In about 1.2 % of the phases (one question every 2 s) the press is **missed** until the next press | SIMULATION | same, and the real shape of the edges |
| **Detection while the radio transmits** | **none.** The driver takes no new press then, because its own RF can look like one | SOURCE, SIMULATION | does not depend on the hardware |
| **Shared line** | PTT and the computer's data use one wire. A held key destroys the data; two active drivers can latch the line (R17) | SOURCE, owner's reports | **needs a radio**: levels, latch, CH340 against the contact |
| **Computer's cancel** | not started by PTT: the computer is not told of a press during its call. It learns from reason 13 or from the aborted call, afterwards | SOURCE | USB and driver delay in Windows and Linux |
| **Queued audio** | 40 ms per unit held | SIMULATION | same |
| Queued modem data | part of the 190 ms | SIMULATION | the modem's real queue |
| **States of the firmware** | gap limit 400 ms → "audio too late" → end words → carrier off | SOURCE, SIMULATION | same |
| **Held key after the call** | not reliable. The radio's own final report goes out on the grounded line, the driver takes its echo for traffic and waits for a release. In the model 0 % of the presses were taken when the report came right at the end, 36 % when it came 5 ms later, 76 % with no report. After 2 s the radio can show "line stuck" | SIMULATION | **needs a radio**: the true order of report and carrier end |
| **New press after the call** | taken in 30–88 ms | SIMULATION | same as detection |
| **Speech on the air after a press the radio saw** | carrier with data at most 60 ms after it | SIMULATION, in steps of 60 ms | synthesizer, amplifier, microphone path |
| **Clipping at the start** | speech in the first 30–39 ms (detection) and up to 60 ms (start) is lost or faint, in M17 and HD LIVE | SIMULATION | **needs a radio**: the real encoder and microphone |

If the radio could see the key (a separate contact), the same firmware would end the computer's call and have the operator on the air within
240 ms (SIMULATION). The wire is the limit, not the program.

## What simulation cannot answer

| ID | Measure with a dummy load, after the owner's approval | Record |
|---|---|---|
| PT-1 | Key down in the middle of a computer's HD LIVE call, 20 times | time until the carrier ends; median and worst |
| PT-2 | The same, key held on for 5 s | how many times the radio takes the held key; does it show "line stuck" |
| PT-3 | The same, release and press again | time until the operator's own carrier |
| PT-4 | Key down during a packet and an HD DATA burst | the burst ends by itself; does anything latch |
| PT-5 | Key down while idle, with the gateway polling, 100 times | missed presses |
| PT-6 | A spoken count that starts with the press | what the other radio hears of the first word |
| PT-7 | Voltage on the shared line: idle, polling, key down, both | levels; no latch |
| PT-8 | TX inhibit and the computer's stop during a call | time until the carrier ends |

PT-1 to PT-4 measure HW-G4, PT-5 is part of HW-G3. A result that differs from this page corrects this page.

## What follows for the product

- UI text: during a computer's transmission "לחיצה על PTT לא עוצרת מיד את שידור המחשב". Never "local PTT stops the computer".
- Instruction for the operator until PT-2 is measured: **wait for the end of the call, then release and press again**.
- A short look-ahead shortens the wait: every unit ahead costs 40 ms. The gateway's 8 units for a recording cost about 200 ms more than 3.
- A shorter gap limit would also end good calls on a slow computer; not proposed without field evidence.
- Real priority needs another wire or contact. That is hardware work and the owner's decision.

## After the call has ended (S8-01, after candidate 2)

None of the times above changed. What changed is what comes after: a computer's voice call that ends because its data stopped now also ends the computer's permission, and the gateway holds what waits until a person allows it again
([evidence](evidence/s8-findings/S8-01/README.md), SIMULATION). In candidate 2 the gateway could transmit again right after the operator had released the key. Not covered: a key held during a computer's packet or HD DATA burst.
**With `m17link-fp3-full` and `m17link-base` the radio does not end the permission itself; the gateway does** ([S8-62](evidence/s8-findings/S8-62/README.md), corrected `8559bd0d`): when a transmission of its own ends and the radio does not say how, the gateway disarms and holds what waits, whether a key was the reason or not. This also covers a packet whose end is not known, so on the daily radio such a text needs a person to allow sending again. Candidate 3 and earlier do not have this. Not tried on a whole radio: a key during a packet or an HD DATA burst.
