<!-- SPDX-License-Identifier: MIT -->
# Validation plan for two DM32s and an RSP1B

**A plan, not a permission.** Nothing here has been done. Every step with a radio needs the owner's explicit approval at that time, by the licence holder, and follows the project's own checklists. Agents
do not flash, key or connect radios. Each stage has a gate; a failed gate stops the sequence.

## The RSP1B's role
A second, independent receiver: frequency, spectrum shape, deviation, frame decoding from recorded IQ with the prototype. It **cannot transmit** and is **not a calibrated instrument**: levels are relative, its
clock is about 0.5 ppm by data sheet, and strong signals nearby create false products. Use an attenuator, low gain and a second gain setting; a product that changes with gain is the receiver's own.
It cannot prove legal emission limits. That needs a real spectrum analyser.

## Sequence

| # | What | Radio on air? | Pass |
|---|---|---|---|
| 0 | **Listening test**: `listening/index.html`, at least 5 Hebrew speakers, ratings saved before revealing | no | IMBE preferred to Codec2 by most listeners in Hebrew |
| 1 | **Legal check** of IMBE (and MBE 2400) with a professional; band plan check with the ministry or IARC | no | written answer |
| 2 | **C port** of framing and K=7 decoder; golden vectors equal, fuzzing, host tests | no | bit-exact |
| 3 | **Research build** in its own profile; size and stack gate; no transmit path linked | no | gate passes, 15 % reserve on the audio stack |
| 4 | **Timing on a radio**: codec and decoder self-test, no RF | no RF | worst case under 15 ms per 20 ms codec frame and under 20 ms per 40 ms receive frame |
| 5 | **Receive only**: standard M17 from radio B, the research build on radio A records its 8 kHz samples; compare with the receiver model | M17, dummy load | response, noise and error rates agree within 1 dB, or the model is corrected |
| 6 | **Baseline**: M17 voice at stepped attenuation, FER for both radios and the RSP1B | M17, dummy load | repeatable within 1 dB |
| 7 | **HD LIVE first burst**: operator keys, low power, dummy load, 2 s | dummy load | RSP1B decodes the header; bandwidth equals M17's within 0.5 kHz |
| 8 | HD LIVE against M17 at the same attenuation, 3 levels, both directions | dummy load | difference to the simulation under 1 dB |
| 9 | **Coexistence**: a standard M17 radio of another maker beside it | dummy load | it stays silent |
| 10 | **HD DATA**: turnaround time, then transfers of 200 B, 1 kB, 5 kB; pull the antenna, restart either side | dummy load | no wrong or double delivery in 200 transfers |
| 11 | Two-level 4800 signal: deviation and bandwidth | dummy load | within 12.5 kHz |
| 12 | On air, legal segment, callsign, short | **yes** | only after 0 to 10 and a separate decision |

## Setup for the conducted steps
Radio → 30 dB power attenuator (10 W) → step attenuator → splitter → second radio and RSP1B. Lowest power. Check with a power meter before connecting a receiver. **Leakage** between two handhelds
often limits the low levels: compare with the cable disconnected; if the receiver still decodes, shield one radio.

## Measure and store
Radio serial label (not a callsign), firmware commit, profile, frequency, power, attenuation, temperature, raw IQ, frame counts. A result is labelled HARDWARE only with these.

## Not to be tested on air
Wide deviation, any rate above 4800, unattended answering, automatic adaptation, transfers longer than a few blocks on a shared channel.
