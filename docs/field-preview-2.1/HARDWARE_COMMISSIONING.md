<!-- SPDX-License-Identifier: MIT -->
# FP2.1 commissioning: two DM-32UVs and the Pi

**This is a plan. No line has been carried out.** The operator does every step and writes `PASS`, `FAIL` or `NOT DONE` with date and
commit. Transmit only where you are licensed, with your callsign, at the lowest power, into a dummy load unless the step says otherwise.
**STOP** means: a failure ends the session and you go back ([way back](#way-back)).

- Radio A: the handheld, `SHAHAR-1`. It runs FP2 (`4720bd3`) today. It stays on FP2 until radio B has passed stages 1 and 2.
- Radio B: the second DM-32UV, later the gateway radio `SHAHARG1`.
- Pi: `oldsdr`, today the receive-only RSP1B gateway. It works; stage 3 changes its software, not its role.

## Stage 0: before touching a radio

| # | Check | Pass when |
|---|---|---|
| 0.1 | FP2 result sheet | what already passed on radio A with FP2 is written down in [ACCEPTANCE_HE](../field-preview-2/ACCEPTANCE_HE.md); the repository has no filled-in sheet |
| 0.2 | Backup of **each** radio, in its own folder ([INSTALL_HE](INSTALL_HE.md), part א) | program memory read twice, equal; calibration page saved. A backup of one radio is not valid for the other **STOP** |
| 0.3 | FP2.1 image | from [clean_build.sh](BUILD_PREFLIGHT.md), hash equal to the recorded one **STOP** |
| 0.4 | An FP2.1 lab kit | built on your own computer with [`tools/fp21/make_kit.sh`](BUILD_PREFLIGHT.md#lab-kit); `KIT PASS`, then `OFFLINE GO` for the radio you install **STOP** |
| 0.5 | Channels | both radios: same M17 frequency and CAN, legal for you |

## Stage 1: radio B alone, FP2.1, no transmission

| # | Step | Expected | Result |
|---|---|---|---|
| 1.1 | Install as [INSTALL_HE](INSTALL_HE.md) says (`CONNECTED GO` first), then read back | `READBACK PASS`: equal to the merged image **STOP** | |
| 1.2 | First start | home screen, no restart loop; `flash`, `cal` and `rf` as before **STOP** | |
| 1.3 | Look at the defaults | location sharing off, Host TX and Remote TX off, no automatic receipts, no gateway callsign **STOP** | |
| 1.4 | TX inhibit on, press PTT | refused; no power on the meter **STOP** | |
| 1.5 | Set role, gateway callsign, report mode and intervals; wait 5 s; power off and on | all kept; sharing, Host TX and Remote TX are off again **STOP** | |
| 1.6 | Change one setting and switch off within 1 s | the old or the new value, never a mix | |
| 1.7 | Type a callsign | "Not valid yet" until it is valid, then "Valid M17 address" | |
| 1.8 | On a spare codeplug: delete the tuned channel, one in a zone, one used by dual watch | refused each time, with the reason | |
| 1.9 | Delete an unused channel, restart | gone; every other channel and zone unchanged **STOP** | |
| 1.10 | Remove a channel from a zone, delete an empty zone | done; the active channel and zone are refused | |
| 1.11 | One hour of receiving, then read the stack and crash record | no crash; free stack not below the recorded floors **STOP** | |
| 1.12 | Go back to FP2 and forward again | FP2 starts normally and ignores the FP2.1 record; FP2.1 finds it again | |

## Stage 2: two radios, dummy loads

| # | Step | Expected | Result |
|---|---|---|---|
| 2.1 | Both idle for 15 min, sharing off | neither transmits **STOP** | |
| 2.2 | Hebrew SMS each way, 10 each | text exact, each shown once | |
| 2.3 | Message with a receipt request | "delivered" only after the receipt | |
| 2.4 | Same, receiver off, then on | bounded retries; the receiver shows it once | |
| 2.5 | Voice each way, 30 s | clear, ends cleanly | |
| 2.6 | A presses and releases PTT while B talks, 10 times | A can send again within 10 s after B stops, without a restart **STOP** | |
| 2.7 | Choose B as Gateway on A, share directed | only B shows position and telemetry; "Sent" in the statistics means transmitted, not received | |
| 2.8 | Change channel on A while sharing | sharing stops **STOP** | |
| 2.9 | Restart A | sharing is off; gateway callsign and intervals are kept **STOP** | |
| 2.10 | TX inhibit on A while a report is due | nothing is sent **STOP** | |

## Stage 3: the Pi, still receive-only with the RSP1B

Follow [RASPBERRY_PI_DEPLOYMENT.md](RASPBERRY_PI_DEPLOYMENT.md).

| # | Step | Expected | Result |
|---|---|---|---|
| 3.1 | Backup, note the commit, upgrade | the web page opens; old messages, recordings, stations and login are there **STOP** | |
| 3.2 | Readiness card | link and data yes; last station heard has its own time; transmission: receive-only | |
| 3.3 | From A: Hebrew SMS, voice, position, DT1 | each stored once; what you allow reaches Telegram once | |
| 3.4 | Turn off A and wait past the stale limits | "heard", "position" and "telemetry" age separately; none stays "current" | |
| 3.5 | Optional: `[maps] online = true`, choose streets | streets with attribution; without Internet the offline map stays and says so | |
| 3.6 | Unplug the SDR, plug it back | the link shows as lost, then returns without a restart | |
| 3.7 | Go back to the noted commit, then forward | both start with the same data | |

## Stage 4: radio B as the gateway radio

Only after stages 1 to 3. Use the checklist in [DM32_BRINGUP.md](../../gateway/docs/hardware/DM32_BRINGUP.md#supervised-commissioning-checklist):
receive, receive voice, send text, send voice, failures. Between its stages stop and decide. Two points matter most:

- Opening the serial port must not key the radio (step 1.1 there): on this cable the data line is also the PTT line.
- An outcome the gateway does not know stays `DELIVERY_UNKNOWN` and is never sent again by itself.

## Stage 5: sound

[AUDIO.md, plan for the FP2 radio](AUDIO.md#plan-for-the-fp2-radio): part A needs no transmission and can be done today on radio A with FP2.

## Way back

| What | How |
|---|---|
| Radio | FP2 merged image, or the maker's firmware: [ROLLBACK_HE](../field-preview-2/ROLLBACK_HE.md). The restore path R1 has been rehearsed in simulation only |
| Pi | the noted commit: [rollback](RASPBERRY_PI_DEPLOYMENT.md#rollback) |
| DM32 gateway | stop its unit and start the RSP1B unit; the database is shared |
