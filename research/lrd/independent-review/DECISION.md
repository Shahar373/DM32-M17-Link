# Decision

**The mathematics of S1 and S2 holds. The gain is real in simulation and rests on one unmeasured property of the receiver chip. Measure that before writing a modem.**

Nothing here or in S1 or S2 is a measurement.

| Question | Decision | Why |
|---|---|---|
| Continue LRD-M research | **CONDITIONAL_GO** | host work on F-03, F-06 and the rest of F-04 now; anything beyond waits for the line test |
| Continue LRD-L research | **GO** | the same gain behind the three detector kinds tried; best in vehicles; should become an equal candidate, at 1.4 kHz deviation |
| Develop diagnostic firmware | **CONDITIONAL_GO** | receive only, separate laboratory profile, as S1's phase 2 has begun; built and audited, owner approves before any flashing |
| Perform physical measurements | **CONDITIONAL_GO** | technically the next step; every one needs the owner's consent; receive-only first |
| Begin production modem implementation | **NO_GO** | line test, spacing, memory and time open |
| Integrate into FP3.1 | **NO_GO** | nothing to integrate; FP3.1 must stay as it is |
| Preserve existing voice architecture | **GO** | LRD must be a separate mode; no finding asks for a change to voice |
| Accept the sensitivity figures as measured product performance | **NO_GO** | simulated, conditional |

## Figures that may be quoted

100 characters of ordinary Hebrew text, confirmed, 90 %, steady signal, simulation. "Expected" adds what this review found and is a judgement, not a calculation.

| | Simulated | Expected on a radio, if its condition holds | Gain at equal time (FP3.1 43.9) | Over the best mode already designed (39.9) |
|---|---|---|---|---|
| **LRD-M 30 ms**, sound detector | 20.8 dB-Hz; 21.4 with the receiver that fits | **21 to 25** | **19 to 23 dB** | 15 to 19 dB |
| LRD-M, unsound detector | 34 or fails | no use | none over LRD-L | |
| **LRD-L** | 30.3 dB-Hz | **30 to 34** | **10 to 14 dB** | 6 to 10 dB |
| Position, LRD-M 30 ms / 60 ms | 19.8 / 16.9 | 20 to 24 / 17 to 22 | 19 to 23 / 21 to 26 dB | |

* Do not quote 25 or 28 dB alone: that is against a link that stops after three tries.
* Do not turn dB into kilometres.
* 60 ms tones only for positions, only after F-03, F-07 and drift are settled.

## Conditions before a production modem may start

1. Line test passed on both of the owner's radios, or LRD-L chosen.
2. Hz per modulation step, counts per Hz, drift at the power to be used: measured on both.
3. Phase 2's fixed-point receiver with estimated tone spacing and 1 s spare, as a whole exchange: headline within 1 dB.
4. Memory: a named block and owner, a build under the project's gates, stack included.
5. A reviewed transmit limit for a 25 s burst.
6. Recorded bursts through a real receiver within 3 dB of simulation.

## To S1

1. Finish the receive-only image; add register 0x4B to the list read; build, audit, check the stack.
2. Add a pass criterion (line width, 35 to 40 dB-Hz) and a 0 / 500 Hz off-tune pair to step A7; drop the 16 to 19 dB as a gain.
3. Measure Hz per step on both radios as soon as a transmission is allowed.
4. Resolve 512 against 676 B of stack, and name the memory block that LRD may borrow.

## To S2

1. Tone spacing estimated by the receiver; all headline points again at 87 to 114 Hz.
2. Finish phase 2's forward fixed-point receiver: publish its thresholds (here 21.1 and 21.4 dB-Hz) in place of the larger one's.
3. Sine, XOR and product detectors in the stress list, for LRD-M and LRD-L.
4. LRD-L at 1.4 kHz as a whole exchange: it is no longer only the fallback.
5. 0.7 to 1 s spare; a longer answer for 30 ms.
6. S5's robust mode in the headline table; 99 % marked as extrapolated; false-event counts per receiver.
7. Text: train on radio-like messages, let the encoder also use the 5-bit pages, state the limit honestly.

## Recommendation

Build nothing yet. One bench session with the receive-only laboratory image, a steady weak carrier and the RSP1B decides whether LRD-M exists. Meanwhile S2 repairs the points that need no radio, and LRD-L is developed in step, since it is the
one that will work in either case.
