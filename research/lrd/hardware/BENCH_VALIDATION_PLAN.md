<!-- SPDX-License-Identifier: MIT -->
# Bench validation plan

**Nothing here has been done.** It needs the owner, the radios and, for part B, permission to transmit. Order matters: step 1 can end the slow-mode idea for an hour's work.

Equipment: two DM-32UV, RSP1B (it only receives), a known load and at least 100 dB of attenuation, coaxial leads, a screened box or tin for the receiving radio. A signal generator with FM, if one can be borrowed, replaces the sending radio in steps 1 to 4 and is much better.

**Safety.** The radios put out watts. Lowest power, first into the load, then attenuators in line before anything else is connected. Never connect a transmitting radio straight to the RSP1B or the other radio. Note RF set-up (A or B), firmware and serial of each radio first.

A bench image needs four things the product does not have: a raw recording of the 8 kHz copy over USB, a transmit test that repeats symbols N times at a chosen deviation, and debug access to registers 0x73, 0x43 and 0x47. All are small; none is written here, since this phase changes no firmware.

## A. Conducted or screened

| # | Question | How | Decides | Pass |
|---|---|---|---|---|
| **1** | **Does a held tone stay?** AFC and high-pass, 0.05 to 10 Hz | send ±300 Hz squares, 0.1, 0.3, 1 and 3 Hz, then a 10 s step; record the 8 kHz copy. Repeat with 0x73 bit 4 set. Both radios | everything below 300/s | with AFC off the step decays with a time constant over 5 s, or as one clean exponential that repeats within 10 % |
| **2** | Is AFC off harmless to voice and M17? | step 1's setting, then ordinary M17 and FM at ±1 kHz offset | whether it can be a mode setting | no change in frame errors |
| **3** | Channel filter: true width, and when the "weak" one acts | noise only, then a stepped carrier, for 0x43 = 0x4048, 0x3048, 0x0048; compare noise at the output, and signal against 0x67 RSSI, falling and rising | the 1 to 2 dB of listening for both; may also explain M17's own limit | a width for each word, and the level of the switch |
| **4** | Gain: counts per Hz from DC to 300 Hz, clipping on noise | tones of known deviation; histogram on noise | calibration, one for all or one each | radios agree within 3 % |
| **5** | **Phase noise and drift** of both ends | unmodulated carrier, 60 s at low and at full power; the RSP1B alone, then radio to radio; rebuild the phase | the lowest rate that works | drift under a quarter of the symbol rate in 25 s; phase error inside one symbol under 0.5 rad rms |
| 6 | Slow 4-FSK is sent as designed | RSP1B records 160, 80, 50/s at D = 300 and 1000 Hz | transmit side | levels within 3 %, no gaps at the 30 ms halves |
| **7** | **Sensitivity, the real answer** | recorded 8 kHz copies of slow frames at stepped levels, decoded on a computer; M17 packets at the same steps by the product | what slow frames gain over M17 packets | at least 10 dB better than M17 at 80/s |
| 8 | A linear detector? | try the untested types of 0x47 with a carrier 1 kHz off tune: a linear one gives a 1 kHz tone whose size follows the level | a second route, without threshold | tone proportional to level |
| 9 | False opening, in both directions | an hour of slow frames into the product image; hours of noise, FM and M17 into the prototype | AUTOMATIC_DETECTION.md | no voice call opened |
| 10 | Processor, stack, heap | prototype in a bench image; `rx_load`, stack and heap views, with speech, screen and USB busy | RESOURCE_BUDGET.md | under 30 % in the busiest half |

Level steps: calibrate C/N0 from the recording itself (power of a carrier against noise in the same filter), not from attenuator labels; radio leakage makes those unreliable below about -110 dBm.
At least 100 frames a point, alternate the modes, give 95 % intervals.

Steps 1, 3, 4 and 5 can be done **with recordings alone** and no new modem. The decoder for step 7 runs on the computer. That is the cheap first session: about half a day once the bench image exists.

## B. Over the air, only with the owner's authorization and licence

1. A few meters, lowest power, one frequency the owner may use: slow frames, then M17, then voice. Checks that old radios stay silent.
2. A fixed path near M17's limit: 50 messages a mode, alternating. Received share, time to confirm, both directions.
3. The same walking and from a car: fading, where the lowest rate may lose to a faster one.
4. RSP1B at the base as the weak-signal receiver. It gives true IQ and is not bound by the DM-32UV's detector, so it bounds what is possible. Its answer goes back through a DM-32UV.

## Stop rules

* Step 1 fails with AFC off, and the droop differs from run to run: no 4-FSK below 300/s. Use balanced wide 2-FSK (S2's fallback) or stop.
* Step 5 fails at 50/s but passes at 160/s: 160/s is the slow mode.
* Step 7 shows less than 6 dB: the rebuilt phase does not work on the real chip; use the faster robust frame S5 designed.
