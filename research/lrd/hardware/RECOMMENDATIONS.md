<!-- SPDX-License-Identifier: MIT -->
# Recommendations

## Decision

**Go to a bench session, not to firmware.** On paper a slow data mode that still works far below M17's threshold fits the existing radio: no new hardware, no more power. The 16 dB (80/s) and 19 dB (50/s) that stood here compared raw bit errors with whole M17 frames and are withdrawn as a gain (LRD-S3, F-09); as raw-error levels, 28.8 and 25.3 dB-Hz, they stand. For whole confirmed messages LRD-S2's phase 2 has the figures, and for one waveform its first choice, 50/s in a frame of about 27 s, is now mine too ([review](S2_PHASE2_REVIEW.md)).
All of it rests on one property nobody has measured: that a tone held for 20 ms and longer comes out of the receiver unspoiled. [Step 1 of the bench plan](BENCH_VALIDATION_PLAN.md) answers that in an hour.

## Candidates

1. **4-FSK, 80 symbols/s, D = 300 Hz, phase rebuilt.** The one to build first. 100 characters and the confirmation in about 8 s. Needs about 29 dB-Hz with the narrow channel filter, 31 while also listening for M17 (there the sync is the limit); M17 packets need 45 for half and 47 to 48 for nine of ten. Tolerates a car better than 50/s, and a small high-pass better too.
2. **4-FSK, 50/s**, same receiver, about 3 dB more. For a base station, walking use, positions. Announced by the same header, not by a second detector. 160/s is the way back if phase noise or drift is worse than hoped.
3. **Wide 2-FSK with balanced words, averaged discriminator, narrow channel filter.** Works even if AFC cannot be switched off. About 6 dB worse than candidate 2 at the same symbol rate, but simple, and proof against a missing low end. S2 has a design.

A faster and nearer gain, separate from all this: **limited soft decisions for standard M17 packets**, about half a dB, a small change on the receiving side only. S5's robust 4800/s data frame (38 to 42 dB-Hz) remains the choice if both 1 and 3 fail.

## Rejected

| Candidate | Reason |
|---|---|
| Slowing the present modem (1200, 800/s) | no gain: 45 to 46 dB-Hz at every rate; refuses under 800/s |
| Averaging the discriminator, narrow 4-FSK | FM threshold: 3 dB gained from 600 to 12.5/s, for 48 times the time |
| 25/s and slower for text | no time for a repeat inside 30 s; needs the low end proven under 0.1 Hz. May stay for positions |
| PSK, QAM, OFDM, anything with amplitude | the transmitter has only frequency; the receiver loses amplitude |
| True IQ reception | not wired to the processor as far as anyone knows |
| GMSK, MSK | pulse fixed; index needs D under 100 Hz at useful rates; no gain without coherence |
| Audio tones over FM | behind the threshold like voice |
| Chirp, 8 or more tones | need dithering or the unproven FM path; S2 may show whether fading justifies that |
| More than 4800/s | nothing to do with range |
| Two or more slow detectors | RAM; one common slow header does the job |

## Conflicts in the requirements

| Wish | Finding |
|---|---|
| Automatic recognition **and** best sensitivity | listening for M17 too costs 1 dB in data, 1.5 to 2.3 dB at the sync |
| Preserve all of FP3.1 **and** add this | `m17link-fp3-full` has 1.8 KB of flash left. Dedicated profile only |
| 100 characters, 30 s, confirmed, **with** repeats | from 50/s up |
| Lowest rate **and** vehicles | under 80/s Doppler at UHF hurts |
| Compatibility | old radios stay silent; they do not understand it either. Both ends need the new firmware |
| Radio to base station with RSP1B | the best direction: true IQ. Back to the radio is candidate 1, so the return path sets the range |

## Order of work

1. Owner: which RF set-up each radio has. Then a bench image with four debug functions (separate task, separate approval).
2. Steps 1, 3, 4, 5: recordings only.
3. If they pass, S2's waveform with measured numbers in place of assumed ones; step 7.
4. Only then a receiver in the dedicated profile, off by default.

## For firmware work later, not done here

* Nothing on the DM-32UV switches the RF chip's AFC off for digital reception, though the vendor's own recipe and RadioFoundry's other radios do. Worth a look even for M17.
* Set-up B's narrower channel filter (3.0 kHz) costs standard M17 about 1 dB in our model.
