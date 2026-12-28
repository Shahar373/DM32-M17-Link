<!-- SPDX-License-Identifier: MIT -->
# What is not known about the radio, and what would settle it

**No physical measurement exists.** Phase 2 built the tool that will read one, tried it on simulated radios with planted faults, and corrected some of phase 1's cost figures. The costs below are SIMULATION.

## The questions, by weight

<!-- table unknowns -->

| If this is so | LRD-M 30 ms | LRD-M 60 ms | LRD-L | What decides it |
|---|---|---|---|---|
| the detector stops at ±300 kHz | +1.6 dB | +2.8 dB | 0 | a weak steady carrier, 20 to 42 dB-Hz (A7) |
| the detector stops at ±100 kHz | +3.6 dB | +5.8 dB | 0 | a weak steady carrier, 20 to 42 dB-Hz (A7) |
| capacitor or AFC, corner 0.1 Hz, not undone | +3.6 dB | +7.1 dB | 0 | 20 noise captures of 5 s, or one of 60 s (A4) |
| capacitor or AFC, corner 1 Hz, not undone | +10.1 dB | +13.3 dB | 0 | 20 noise captures of 5 s, or one of 60 s (A4) |
| gain wrong by 2 % | +0.3 dB | +0.6 dB | 0 | a steady carrier: the scan finds it |
| gain wrong by 5 % | +2.1 dB | +4.0 dB | 0 | a steady carrier: the scan finds it |
| samples clip at 2.8 kHz | +10.1 dB | +12.7 dB | 0 | any noise capture |
| extra noise after the detector, 60 Hz rms | +0.3 dB | +0.7 dB | - | a weak steady carrier, 20 to 42 dB-Hz (A7) |
| clocks 30 ppm apart | - | - | fails | a paired recording with an SDR |

<!-- end -->

"Lead" is what LRD-M has over LRD-L in the model: 9.5 dB with 30 ms tones, 10 dB with 60 ms, 11 dB for positions. When the loss reaches it, LRD-L is as good and simpler.

## Corrections to phase 1

Phase 1's files stay as they were. These figures replace what they say:

| Phase 1 | Now | Why |
|---|---|---|
| a detector that stops at ±300 kHz costs 1.1 dB (60 ms tones) | **3.9 dB**, 3.1 dB with 30 ms (1.1 and 1.5 dB of it are there without any stop) | simulated at 768 kHz the fastest clicks do not exist. The figure settles from 3 MHz up |
| ±100 kHz: 5.8 dB | **6.9 dB**, 5.1 dB with 30 ms | the same |
| at 23.5 dB-Hz 30 ms text gets through a ±50 kHz detector 95 % of the time (`stress_fallback.csv`) | too kind for the same reason. Whole messages, simulated finely: [RESULTS](RESULTS.md) | |

S1's contract quotes phase 1's 1.1 dB. S1 should take the new figure.

## New in phase 2

* **A digital detector that takes phase steps modulo one turn does no harm** at 48 or 192 kHz: a click is then a whole turn whatever the rate. Harm comes from a detector, or anything after it, that **stops** at a frequency.
* **A slow detector alone does no harm** (1 or 10 µs). Slowness before a limit even helps: 1 µs, then ±100 kHz costs 3.8 dB instead of about 7 at 60 ms.
* **Samples that clip at 2.8 kHz cost 10 dB and more, at 1.4 kHz everything.** So the receive gain at the tap must stay where S1 found it (full scale about 5.6 kHz), and never be raised.
* **A high-pass of 0.03 Hz already costs 60 ms tones about 4 dB** if nobody undoes it.

## What each recording can settle

Steps A0 to A7 are LRD-S1's (`MEASUREMENT_PLAN.md`). All are receive-only. **Each needs the owner's decision to put S1's laboratory image on one named radio**, which has not been given.

| Step | Settles | Does not settle |
|---|---|---|
| A3, A4: noise, 20 × 5 s or 60 s | clipping, audio response, a capacitor or an AFC that follows noise: corners from 0.3 Hz up with 20 × 5 s; one gapless 60 s also shows 0.1 Hz about every second time | **whether the phase survives.** Neither recording length nor statistics help |
| A5: the same with AFC off | whether a dip is the AFC | |
| **A7: a weak steady carrier, 5 s or more** | **LRD-M or LRD-L.** Clicks, phase, gain to about 0.3 %, AFC on a signal, drift | sensitivity in dBm |
| Pair with the RSP1B, two antennas | the same for a modulated signal; the clock difference | which receiver hears better |

## The carrier for A7

* **Level:** 20 to 42 dB-Hz, best about 30. That is weak: 11 dB *below* the noise in 12.5 kHz. An ordinary signal that is heard well is 20 to 40 dB too strong and settles nothing, because it makes no clicks. The laboratory says so.
* **Place:** 100 to 300 Hz beside the center, so that an AFC shows by pulling it.
* **Length:** 5 s, the quiet capture S1's proven cable speed allows. Three or more.
* **Source:** something that is on the air or in the room anyway: S1 looks for lines the radio makes itself; also a distant beacon, an unmodulated carrier, a leak of a computer or clock. **Nobody transmits for this.**
* **Steady?** Record it at the same time with the RSP1B on its own antenna. `python -m lrdlab sdr FILE --offset HZ` says whether the source itself holds.
* **No tone found is a result too**, when the SDR sees the carrier in the channel at the same time: a high-pass of 0.3 Hz or a detector that stops at ±20 to 50 kHz makes the tone vanish from the rebuilt phase. Without the SDR it may simply not be there.
* **Then once more** 10 to 15 dB stronger or weaker, still in the window: a shortfall that grows with level is slow phase noise, one that does not is the clicks.

## What stays blocked

| Blocked | Needs |
|---|---|
| everything above | the owner's decision on S1's laboratory image; until then no DM32 sample exists |
| sensitivity in dBm, noise figure | calibrated generator, known attenuators |
| LRD-M against IQ in dB on one signal | both receivers on one antenna: splitter, attenuators, and no transmitter on that cable |
| a known LRD burst received at known levels (a real threshold) | a sender. The DM32 must not be cabled without a rated load and about 100 dB of attenuators; the ADALM-PLUTO does not work |
| drift, spectrum and heat of a DM32 that sends for 26 s | dummy load, spectrum analyzer, a separate permission to transmit |
| cycles and stack in the radio | a firmware prototype |
