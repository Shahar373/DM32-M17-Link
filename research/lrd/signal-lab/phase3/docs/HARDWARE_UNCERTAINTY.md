<!-- SPDX-License-Identifier: MIT -->
# What the radio may do to it, and when to fall back

**No physical measurement exists.** All costs here are SIMULATION: the compiled receiver behind a simulated discriminator with one fault at a time. They are envelopes to compare a recording with, not predictions.

## One fault at a time

Threshold: 90 % of 1190-tone bursts found and decoded, standing still.

<!-- table hardware -->

<!-- end -->

How to read it:

* **The lead over LRD-L is what may be lost.** LRD-L's 30.3 dB-Hz is phase 2's figure for a wide detector; these faults leave it alone (phase 2, same model).
* "Known" means: the corner was measured beforehand and the receiver undoes it. The prototype can (`hp` in `lrd_par_t`), corners up to 5 Hz. The service leaves it at 0, because nobody knows the corner.
* 40 bursts a level and coarse steps: the figures are good to about half a dB, the worse ones to one or two.
* "Constant 500 Hz" fails for some because it comes on top of a carrier error of up to 1 kHz. The finder searches about ±1.1 kHz in all.
* "Drift 15 Hz/s" is beyond what the tracker follows. Oscillators in a radio are expected near 1 Hz/s; 5 is fine.
* A fault that was not modelled is not ruled out.

## Envelopes

| Case | What it means here | Judgement |
|---|---|---|
| Favourable | a digital detector that does not stop, or takes steps modulo one turn; samples wide; no high-pass | full sensitivity |
| Moderate saturation | the detector stops at ±300 or ±100 kHz | 0.5 to 2 dB lost, most of the lead stays |
| Strong saturation | ±50 kHz: about 3.5 dB lost. ±20 kHz: the whole lead | still useful at the first, not at the second |
| Unknown response near zero | high-pass, AFC that follows noise, not known beforehand | **the worst risk**: a corner of 0.1 Hz already takes most of the lead, 1 Hz more than all of it |
| Known high-pass | the same corner, measured and undone | recovered in full up to 5 Hz. At 1 Hz an error of 10 % in the corner did no harm |
| Gain error | samples too large or too small by a fixed factor | nothing at 2 %, up to 2 dB at 5 %, 3.5 dB at 10 %; must be calibrated |
| Drift | the carrier moves during the burst | 5 Hz a second costs nothing, 15 cannot be followed |
| Filter setting | 1.7, 3 or 3.75 kHz | the signal is 0.7 kHz wide and may lie 1 kHz off: 3 kHz or more |

**Do not assume "nearly as good as with IQ".** Phase 1 put the loss of a detector that stops at ±300 kHz near 1 dB; phase 2 found 3 to 4 dB in the energy of its longer and weaker tones, and 1.3 dB or more in whole messages. This waveform works at a higher level with shorter tones, where the detector makes fewer false turns, and loses less. That holds for this model of a detector. **Where the DM-32UV's stops, nobody knows.**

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
