<!-- SPDX-License-Identifier: MIT -->
# What the radio may do to it, and when to fall back

**No physical measurement exists.** All costs here are SIMULATION: the compiled receiver behind a simulated discriminator with one fault at a time. They are envelopes to compare a recording with, not predictions.

## One fault at a time

Threshold: 90 % of 1190-tone bursts found and decoded, standing still.

<!-- table hardware -->

| The radio | 50 symbols/s decoded, 90 % | cost | lead over LRD-L (30.3) |
|---|---:|---:|---:|
| phase 1's radio (nothing stops, steep filter) | 21.7 | -0.1 dB | +8.6 dB |
| wide digital discriminator, no fault | 21.8 | +0.0 dB | +8.5 dB |
| stops at 300 kHz | 22.3 | +0.4 dB | +8.0 dB |
| stops at 100 kHz | 23.5 | +1.7 dB | +6.8 dB |
| stops at 50 kHz | 25.3 | +3.4 dB | +5.0 dB |
| stops at 20 kHz | 29.7 | +7.9 dB | +0.6 dB |
| bends at 100 kHz | 23.6 | +1.7 dB | +6.7 dB |
| high-pass 0.03 Hz | 21.9 | +0.0 dB | +8.4 dB |
| high-pass 0.1 Hz | 29.0 | +7.1 dB | +1.3 dB |
| high-pass 0.3 Hz | 30.4 | +8.6 dB | -0.1 dB |
| high-pass 1 Hz | 34.1 | +12.2 dB | -3.8 dB |
| high-pass 0.3 Hz, known | 21.8 | -0.1 dB | +8.5 dB |
| high-pass 1 Hz, known | 21.8 | -0.1 dB | +8.5 dB |
| high-pass 1 Hz, known 10 % wrong | 21.3 | -0.5 dB | +9.0 dB |
| high-pass 5 Hz, known | 21.5 | -0.3 dB | +8.8 dB |
| AFC 0.1 Hz | 29.2 | +7.3 dB | +1.1 dB |
| AFC 1 Hz | 32.3 | +10.5 dB | -2.0 dB |
| gain 2 % high | 21.8 | -0.1 dB | +8.5 dB |
| gain 5 % high | 21.9 | +0.1 dB | +8.4 dB |
| gain 5 % low | 23.6 | +1.8 dB | +6.7 dB |
| gain 10 % high | 25.3 | +3.4 dB | +5.0 dB |
| drift 5 Hz/s | 21.7 | -0.2 dB | +8.6 dB |
| drift 15 Hz/s | **not reached** (best 0 % at 21) | – | none |
| phase noise 1 rad2/s | 21.5 | -0.4 dB | +8.8 dB |
| phase noise 5 rad2/s | 22.2 | +0.3 dB | +8.1 dB |
| constant 500 Hz | **not reached** (best 88 % at 26) | – | none |
| filter 3.0 kHz | 21.3 | -0.6 dB | +9.0 dB |
| filter 1.7 kHz | 20.9 | -0.9 dB | +9.4 dB |
| clips at 2.8 kHz | 29.7 | +7.8 dB | +0.6 dB |
| clips at 5.6 kHz | 21.8 | +0.0 dB | +8.5 dB |

<!-- end -->

How to read it:

* **The lead over LRD-L is what may be lost.** LRD-L's 30.3 dB-Hz is phase 2's figure for a wide detector; these faults leave it alone (phase 2, same model).
* "Known" means: the corner was measured beforehand and the receiver undoes it. The prototype can (`hp` in `lrd_par_t`), corners up to 5 Hz. The service leaves it at 0, because nobody knows the corner.
* **The two stops at 300 and 100 kHz were measured again, better**, on the same noise with and without the stop. These figures replace the two lines above:

<!-- table saturation_paired -->

| C receiver, 50 symbols/s, the same noise with and without the stop | 90 % decoded, dB-Hz | 95 % interval | cost of the stop, dB | 95 % interval |
|---|---:|---:|---:|---:|
| no stop | 21.61 | 21.50–21.72 | – | – |
| the detector stops at 300 kHz | 22.28 | 22.18–22.37 | **+0.67** | +0.56 to +0.78 |
| the detector stops at 100 kHz | 23.55 | 23.45–23.64 | **+1.94** | +1.80 to +2.08 |

<!-- end -->

* 40 bursts a level and coarse steps: the figures are good to about half a dB, the worse ones to one or two.
* "Constant 500 Hz" fails for some because it comes on top of a carrier error of up to 1 kHz. The finder searches about ±1.1 kHz in all.
* "Drift 15 Hz/s" is beyond what the tracker follows. Oscillators in a radio are expected near 1 Hz/s; 5 is fine.
* A fault that was not modelled is not ruled out.

## Envelopes

| Case | What it means here | Judgement |
|---|---|---|
| Favourable | a digital detector that does not stop, or takes steps modulo one turn; samples wide; no high-pass | full sensitivity |
| Moderate saturation | the detector stops at ±300 or ±100 kHz | about 0.7 and 1.9 dB lost, most of the lead stays |
| Strong saturation | ±50 kHz: about 3.5 dB lost. ±20 kHz: the whole lead | still useful at the first, not at the second |
| Unknown response near zero | high-pass, AFC that follows noise, not known beforehand | **the worst risk**: a corner of 0.1 Hz already takes most of the lead, 1 Hz more than all of it |
| Known high-pass | the same corner, measured and undone | recovered in full up to 5 Hz. At 1 Hz an error of 10 % in the corner did no harm |
| Gain error | samples too large or too small by a fixed factor | nothing at 2 %, up to 2 dB at 5 %, 3.5 dB at 10 %; must be calibrated |
| Drift | the carrier moves during the burst | 5 Hz a second costs nothing, 15 cannot be followed |
| Filter setting | 1.7, 3 or 3.75 kHz | the signal is 0.7 kHz wide and may lie 1 kHz off: 3 kHz or more |

**Do not assume "nearly as good as with IQ".** Phase 1 put the loss of a detector that stops at ±300 kHz near 1 dB; phase 2 found 3 to 4 dB in the energy of its longer and weaker tones, and 1.3 dB or more in whole messages. This waveform loses less because its tones are shorter: every false turn shifts the phase for good, and a short tone sees fewer of them ([step by step](REVIEW_QUESTIONS.md#1-saturation-at-300-khz-why-31-to-39-db-in-phase-2-and-about-05-db-in-phase-3)). That holds for this model of a detector. **Where the DM-32UV's stops, nobody knows.**

## When to fall back to LRD-L

LRD-L (tones at ±300 and ±900 Hz, measured by frequency) does not need the phase. The long-range mode becomes LRD-L **instead**, if a recording shows one of these:

1. **The phase does not survive.** A steady weak carrier (step A7 of S1's plan) at 25 to 30 dB-Hz shows tones that do not add up over 20 ms.
2. **The loss reaches the lead.** Detector loss, measured on that carrier, of 6 dB or more. At 9 dB LRD-L is as good. The other 3 dB are the reserve for what else goes wrong.
3. **A high-pass or an AFC above 0.03 Hz** that cannot be switched off and differs from radio to radio or from burst to burst. If it is constant, undo it and test again.
4. **Samples clip** below about 4 kHz and the gain at the tap cannot be lowered.
5. **Samples get lost without a word** more than once in ten bursts and the firmware cannot be made to report it.

If none holds in the recordings of at least two radios, the 50-symbol/s mode goes on to S7's gate G4. A single noise recording fulfils neither side: it can find 3 and 4, it cannot show 1 or 2.

## What each open question needs

| Question | Who | Needs |
|---|---|---|
| Does the detector stop, and where? | S1, step A7 | a weak steady carrier, laboratory image |
| Corner and AFC near zero | S1, steps A4 and A5 | noise captures, 20 × 5 s or one of 60 s |
| Clipping | S1, step A3 | any noise capture |
| Exact gain, counts per hertz | S1, A7 | carrier at two known offsets |
| Cycles, stack, lost blocks | S7 | the profiler on a radio |
| Can the key be read in a pause of the carrier? Can it be read while sending? | S1 or S7 | keying measured on a dummy load, **with the owner's approval**. The pause's cost is in [RESULTS](RESULTS.md) |
| Does the transmitter send four steady tones for 24 s at the right deviation? Heat, duty cycle | S7 | the same |
| Sensitivity in dBm | nobody yet | a calibrated generator |
