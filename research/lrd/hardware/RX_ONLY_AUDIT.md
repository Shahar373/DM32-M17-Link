<!-- SPDX-License-Identifier: MIT -->
# Can the laboratory image transmit?

**By code, no path was found; that no RF leaves the radio is not proven.** Only a measurement on the radio can show that (A0 in [MEASUREMENT_PLAN](MEASUREMENT_PLAN.md)). Nothing here has run on a radio.

## Four layers

| | Layer | From | Evidence |
|---|---|---|---|
| 1 | The state machine never keys: `tx_held()` and `tx_check()` are constant (`radio_sm.c:1835, 1856`); the board's `tx()` returns false (`radio_dm32.c:596`) | FP3.1, `RX_ONLY` | in the image `tx()` is 4 bytes |
| 2 | The modem's transmit code is not there: no encoder, no framer, no burst queue, no FM key-up | FP3.1, `NO_TX_PATH`, and the profile | **0 of 37** such functions linked. Each name was checked to exist in the full image, so a renamed one cannot pass as absent |
| 3 | One lock at the lowest function of each thing a transmission needs: PA select pins, the RF chip's state word, the DMR burst's key-up | laboratory | host test over every pin and all 65,536 words; calls seen in the disassembly |
| 4 | Refusals are counted; the tool reads PA pins, their direction, PA drive, RF state and FM PTT before each capture and will not start if one looks on | laboratory | host test for each of six faults |

The lock is one rule for the whole image, not a check at each feature: a PA select pin is never driven high; FD6818 register 0x30 takes only idle (0x0000, 0x0200) or receive (0xBFF1), never the transmit word 0xC1FE; the PA drive converter is only ever written 0.

## Every way a radio starts to send

"Gone": the feature is not in the image. "Held": the request can happen and ends at layer 1.

| Entry | In this image | |
|---|---|---|
| PTT key, side keys | held | key is still scanned |
| PTT by the cable: the host's line **is** the PTT line | held | in FP3.1 a filter is all there is; here a press means nothing |
| VOX | gone | |
| M17 text, voice, HD data, M17 beacons and position | gone | packet and voice off |
| DMR text, ARS, LRRP, GPS, telemetry | gone | |
| DMR answers and acknowledgements | gone | signaling, data, talker alias off; the burst queue is not linked |
| Emergency, lone worker | gone | the screen's text remains, no function behind it |
| APRS | gone | the menu page remains |
| P25, NXDN, trunking registration, roaming | gone | |
| DTMF, tones, roger beep | gone | |
| Gateway, SDK, KISS, MMDVM, PPP | gone | the KISS decoder is not linked; hotspot off |
| Debug link: PTT, keys, audio, bench transmit, chip registers, settings, codeplug, flash | refused | list of 6 plain commands, 3 radio operations; test over all 127 numbers |
| Start-up, timers, scan, battery save, satellite, crash report | gone or without a key-up | |
| Settings left in the owner's codeplug (auto answer, beacon, VOX, power-on channel) | without effect | read, but what would act on them is gone or held |
| Loader mode over the cable (PTT + SK1 at power-on) | **outside the image** | the radio's own loader, as in any firmware |

## A finding in FP3.1

FP3.1's strictest receive-only build (`NO_TX_PATH`) still links `burst_on`, which writes the RF chip's transmit word and the PA drive. Nothing was found that calls it with a burst there, since no burst is ever queued. The laboratory image empties the function and locks the register. Nothing was changed in FP3.1; it may be worth doing the same there one day.

## Not written either

The data flash's write and erase are refused at their lowest function, and the chip driver's program and erase code is not linked. Codeplug, settings and contacts stay as they were. **Putting the image on the radio is itself a write** of the program area.

@REVIEW@

## Proven, and not

| Statement | How |
|---|---|
| no transmit start, feed or encoder in the image | static, on the image |
| the locks refuse every other value | host test |
| only listed requests are answered | host test of the firmware's code |
| the PA is off during start-up, before the firmware runs, and in the loader | **not proven**: board and boot code |
| no RF on the antenna; local oscillator leakage | **not proven**: needs a receiver beside the radio |
| the RF chip has no other way to its transmit state than 0x30 | from public notes and FP3.1's driver, **not proven** |
