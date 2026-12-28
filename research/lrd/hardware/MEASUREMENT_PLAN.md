<!-- SPDX-License-Identifier: MIT -->
# Measurement plan, by the equipment there is

**Nothing here has been done.** It replaces the order of [BENCH_VALIDATION_PLAN](BENCH_VALIDATION_PLAN.md), which assumed a load and 100 dB of attenuators; that plan's steps keep their numbers and wait in B and C.
Every step needs the owner's decision to put the laboratory image on one radio, named, and the image by its hash. The other stays on FP3.1. **Before that:** a fresh backup of that radio and a rehearsed way back to FP3.1 (HW-G2), and the decision table below agreed with LRD-S3 before anything is recorded (`docs/fp31/lrd/LAB_PROFILE.md`).

## A. One DM-32UV, receiving only, no signal

Radio, its programming cable, a computer. **One radio is enough for all of A.** First with nothing on the antenna socket and the radio in a closed metal box, if there is one; a radio is not harmed by receiving without an antenna.

| # | What | How | It tells | It does not tell |
|---|---|---|---|---|
| A0 | Is it safe and does it talk | `info`, registers: PA selects low, PA drive 0, refusal counters 0 | software state of the transmitter | that no RF leaves it: watch the frequency with the RSP1B **on its own antenna, unconnected** |
| A1 | Transport | 10 quiet captures at 115200; then 250000, 375000, 750000 | which rates this cable carries; CRC errors, retries, block times | |
| A2 | Sample clock and continuity | block numbers and times | lost halves, interrupt delay, rate against the radio's own clock | absolute rate (same clock) |
| A3 | Noise figures | mean, RMS, histogram, share at both limits, spectrum | offset; clipping; the channel filter's shape from the noise spectrum, for each set-up as found | noise figure, sensitivity |
| **A4** | **Is DC there?** | **20 quiet captures of 5 s, or one of 60 s: fit the notch at 0 Hz** | **a capacitor, or an AFC that works on noise, and its corner** | an AFC that waits for a signal |
| A5 | AFC | A4 again with 0x73 bit 4 set (`--afc-off`; until the capture ends) | any difference is the AFC | none does not clear it: see above |
| A6 | Cable noise | A3 quiet against A3 read while running | whether long captures may be trusted | |
| A7 | Free carriers | tune to a steady carrier the radio makes itself (multiples of its reference; looked for, not known) or one on the air; **weak: 20 to 42 dB-Hz, best near 30, never above 44**; 100, 200 and 300 Hz beside it, and 0 against 500 Hz as a pair; each at least 5 s without a gap, three times or more | whether a held tone stays: **the direct answer for LRD-M**; whether clicks survive the discriminator; a rebuilt line in the spectrum | level in dBm |

### Why A4 works

Without a signal the discriminator clicks all the time, and clicks are as strong at 0 Hz as at 100 Hz. Whatever takes away DC therefore leaves a notch in plain noise. In the model ([noise_only.json](results/noise_only.json), **SYNTHETIC**), lowest and highest of all tries:

| True corner, Hz | one capture of 5 s | **20 of 5 s** | one of 60 s | one of 240 s |
|---|---|---|---|---|
| none | 0 to 0.94 | **0 to 0.11** | 0 to 0.05 | 0 to 0.01 |
| 0.1 | 0 to 1.0 | 0.04 to 0.14 | 0.03 to 0.16 | 0.07 to 0.10 |
| 0.3 | 0 to 1.3 | 0.24 to 0.31 | 0.15 to 0.39 | 0.21 to 0.28 |
| 1 | 0.3 to 2.1 | 0.80 to 0.94 | 0.74 to 1.1 | 0.80 to 1.0 |
| 3 | 1.3 to 4.6 | 2.4 to 2.9 | 2.3 to 3.1 | 2.4 to 2.9 |

So the proven 115200 is enough for a corner of **0.3 Hz or more**: twenty captures of 5 s, about five minutes. **Not for 0.1 Hz:** there the figures overlap those of no corner at all, and S2's phase 2 finds it in 4 of 100 tries (54 of 100 in one capture of 60 s). A clean A4 at 115200 therefore says "below 0.3 Hz" and no more. **That clears no held tone:** between 0.1 and 0.3 Hz 30 ms symbols go from standing to failing, and 50 symbols/s lose 1.4 dB at 0.1 Hz already. The carrier of A7 has to decide; 60 s without a gap needs 230400 baud or more. Limits: slow noise of the radio's own electronics (1/f) would fill the notch and hide a corner; seen as a rise towards 0 Hz, the result is then "not decided".

**What does not work:** a discriminator that cuts clicks short cannot be told from noise alone. In the model the ratio of low to high noise moves by 0.2 to 0.8 dB between no limit and ±20 kHz, no more than its own scatter. That needs a carrier (A7, B2).

### Decision after A

| Seen | Then |
|---|---|
| no notch, or a corner that repeats within 10 % | LRD-M stays open; go to A7, then B |
| notch, gone with the AFC bit set | LRD-M with AFC off; check M17 and FM with it (B) |
| corner of 1 Hz and more that moves | LRD-M at 15 ms symbols at most; plan for LRD-L |
| A7: line stands, beside the carrier too | the main risk of LRD-M is gone |
| A7: the line walks to the center | AFC; repeat with the bit set. If it still walks, LRD-L |

**If the phase cannot be rebuilt,** LRD-L stays possible: it averages the discriminator and needs no DC (S2: works with a corner up to 5 Hz). It needs its outer deviation at 1.0 to 1.4 kHz if the 1.7 kHz weak-signal filter acts, which A3 and B1 show. It gives about 10 dB less range margin than LRD-M (30.3 against 20.8 dB-Hz).

### What counts as passed in A7

Set before anything is recorded; from LRD-S3's review and LRD-S2's phase 2.

| Question | Pass | Fail | In between |
|---|---|---|---|
| does a held tone stay (line width of the rebuilt carrier) | under 1 Hz | 2 Hz or more | repeat, longer |
| do clicks survive (growth from 15 to 120 ms against 3 dB per doubling, S2's `deficit_db`) | S2's rule in `lrdlab/decide.py`, at least three captures | the same | "not decided"; no result from a single capture |
| does it work beside the center | 0 and 500 Hz off give the same | the line walks or differs | AFC or a folding detector: repeat with `--afc-off` |

A strong carrier hides everything: above 44 dB-Hz there are no clicks to lose. The laboratory image names every setting that moved during a capture (`settings_changed_during_capture`); such a capture does not count.

## B. Two DM-32UV and the RSP1B: only after a separate authorization

**Blocked by equipment.** A DM-32UV sends watts; the RSP1B and a second radio stand milliwatts at most. **No cable from a transmitting radio to a receiver** until there is a rated load or power attenuator, a further chain of about 100 dB, and screening, all chosen and checked for the radio's highest power, not its set power.

| # | What | Bench plan step |
|---|---|---|
| B1 | filter words and the weak-signal switch against level | 3 |
| B2 | rebuilt line at about 25 dB-Hz, 60 s; discriminator saturation (S2's Q1, Q2) | 1 |
| B3 | drift and phase noise of the sender over 25 s; TOT and heat | 5 |
| B4 | slow symbols as sent, seen by the RSP1B | 6 |
| B5 | slow frames against M17 at the same levels | 7 |

C/N0 is read from the recording, so B compares modes and needs no calibrated level. The laboratory image cannot send; B needs FP3.1 or another image on the sender, which is not written here.

## C. Needs calibrated equipment

| What | Needs |
|---|---|
| sensitivity in dBm, noise figure | calibrated generator, known attenuation |
| counts per Hz to 2 % below 300 Hz (LRD-M at 60 ms symbols) | generator with exact, DC-coupled FM. With A7 the radio's own 10 Hz tuning steps against a steady carrier may do: to be tried |
| spurious emission, power, occupied bandwidth | spectrum analyzer, rated load |

**No sensitivity figure may be derived from A or B.** The capture format has `gain_calibration.status` for this; the tool writes `nominal`.
