<!-- SPDX-License-Identifier: MIT -->
# How a recording becomes a judgement

Code: `lrdlab/decide.py`. Tests: `tests/test_analysis.py`. Every threshold below comes from simulated receivers with known faults; none has met a radio.

## The six classes

| Class | Meaning |
|---|---|
| `SUPPORTED_BY_MEASUREMENT` | hardware recordings show it |
| `PROMISING_REQUIRES_MORE_DATA` | nothing speaks against it, but this is not enough |
| `INCONCLUSIVE` | this recording cannot answer the question |
| `DEGRADED` | a fault was seen; the text says how much it costs and whether it can be undone |
| `INCOMPATIBLE` | the fault takes all the gain, or cannot be undone |
| `INVALID_CAPTURE` | the file was refused |

## Rules nothing can override

1. A refused file gives no other judgement.
2. Synthetic and host-test recordings reach "promising" at most. They are never judged together with hardware.
3. "Supported" for clicks, phase, AFC, gain and drift needs **two hardware recordings that agree**. Integrity, response and range are facts about a file: one is enough.
4. **Noise alone never says that the phase is intact.** It can only show faults.
5. LRD-M and LRD-L never get past "promising". That would need known transmissions decoded at known levels. This laboratory therefore cannot give a GO.
6. When recordings disagree the fault counts, and the page names the recording. A rejected file is always mentioned.
7. A fault in range, drift or response reaches LRD-M's judgement too.

## Each criterion

| Criterion | Looked at | Pass | Fault |
|---|---|---|---|
| Capture integrity | size, hash, count, gaps | all agree, a stretch of 4.5 s or more | samples lost without a place: degraded |
| Frequency response | spectrum of the noise; against the SDR when a pair is strong enough | 100 Hz within 3 dB of 1 kHz, 3 dB point over 1500 Hz | else degraded; a weak low end alone is inconclusive, since a strong signal does that too. Noise shows filter and wiring together |
| Click preservation | **growth** of a weak steady tone (below) | shortfall under 1 dB, two scatters included | shortfall surely over 0.8 dB |
| Dynamic range | pile-up at the largest codes | none, or under 0.1 % of samples at 5 kHz or more | ends under 5 kHz: degraded. Under 3.3 kHz: incompatible at that gain setting |
| Gain | the factor at which a tone up to 40 dB-Hz holds together best | within 2 % | over 2 %: degraded, and corrected in software |
| AFC, high-pass | dip of the noise spectrum at 0 Hz; or a carrier 50 Hz and more off center that stays | no dip and any corner under 0.1 Hz (0.2 Hz pooled), or the carrier moves less than 1.5 % of its distance in the time tested and keeps its strength | evidence of 12 or more |
| Phase | as clicks, in LRD-M's terms | as clicks | expected loss at 30 ms reaches 9.5 dB: incompatible |
| Drift | slope of the carrier | up to 1 Hz/s | over 3 Hz/s |
| Loss against IQ | a pair on **one** antenna | | two antennas: always inconclusive |
| LRD-M 30, 60 ms | all of the above | everything tested holds | loss over 1.5 dB: degraded. Loss as large as its lead over LRD-L (9.5, 10 dB): incompatible |
| LRD-L | corner, response | nothing against it | corner over 5 Hz, or a narrow band |

## The growth test

A steady tone collects energy with time. From 15 to 120 ms it must gain 9.03 dB. When clicks lose area, or the gain is wrong, or something moves the phase slowly, the long tone gains less. The shortfall is what the laboratory reads.

| Simulated receiver, 30 dB-Hz, 40 s (`results/carrier_faults.csv`) | Shortfall |
|---|---|
| intact | -0.2 ± 0.1 dB |
| gain 5 % wrong | -0.2 dB after the scan, which finds the 5 % to 0.3 % |
| detector stops at ±300 kHz | 2.6 dB |
| ±100 kHz | 6.0 dB |
| ±50 kHz | 8 dB, if the tone is found at all |
| 60 Hz rms noise added after the detector | 1.2 dB |

**It works between 20 and 42 dB-Hz,** in a pair up to 38. Below, the tone is not found. Above, there are too few clicks to judge: at 50 dB-Hz a detector that stops looks intact, so the page then says "too strong" and not "intact". Five seconds are enough: `results/carrier_short.csv`, table in [RESULTS](RESULTS.md).

What can imitate a fault: a source that wanders. The SDR on its own antenna checks that; without it the page says so. What can hide a fault: nothing known in the model. An unsteady source makes the result worse, never better.

## The dip at zero frequency

Without a signal the discriminator's noise is as strong at 0 Hz as at 100 Hz. A capacitor or an AFC takes the slow part away. The laboratory fits a first-order high-pass to the slow spectrum (below 6 Hz) and compares it with "nothing there". Evidence is twice the difference of the log likelihoods. Clean carriers up to 40 dB-Hz gave 6.0 at most, so 12 is a finding and 6 to 12 a hint. Above 41 dB-Hz the signal itself quiets the slow part of the noise, so such recordings are not used for this, nor for the frequency response. Detection rates: [RESULTS](RESULTS.md).

It cannot see: an AFC that only works on a signal; a corner hidden by slow noise of the radio itself.

## Can click preservation be read from noise alone?

No. A classifier with all noise statistics (level, kurtosis, spectrum ratios, peak rate, share at the rail) was given intact receivers and ones that stop at 300, 100, 50 or 20 kHz. With filter, audio response and gain as unknown as they are today it is right 50 to 60 % of the time down to ±50 kHz, which is close to guessing, and 88 % at ±20 kHz. If those three were known exactly, level alone would show ±100 kHz and less. LRD-S1 found the same with its own model.

## Pairs

The two receivers have different oscillators, clocks, start times, gains and noise. Alignment uses the picture of the signal in time and frequency, then refines it piece by piece. It refuses when fewer than 60 % of the pieces agree on the time, and for bare carriers, which have no time marks.

| May be concluded from two antennas | May not |
|---|---|
| whether the DM32's phase follows the signal, with the modulation taken off by the SDR | which receiver is more sensitive |
| difference of clocks and carrier | loss in dB against IQ |
| gain and response, where both are strong | anything about the noise, sample by sample |
| | a common phase: there is none, and none is assumed |
