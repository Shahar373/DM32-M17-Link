# Physical model audit

**The mathematics is sound. Whether the DM-32UV's receiver chip fulfils its conditions is unknown, and no simulation can tell.** S1 and S2 both say so for part of the conditions; this audit adds three they
did not name (P-1, P-3, P-4) and a cheaper test.

## The path

antenna → FD6818 (mixer, low or zero IF, channel filter, *some* frequency detector, audio filter) → analog output → HR_C7000 ADC, 8 kHz, 16 bit → processor. No IQ is available.

Four different things are called "frequency samples". Only two of them allow the phase to be rebuilt:

| Kind of sample | Rebuilt phase right? | Loss against closed form, 30 ms / 60 ms |
|---|---|---|
| Phase difference over the whole sample period, or the frequency averaged over it | yes | 1.25 / 1.02 dB |
| Frequency through a low-pass with a known response, then sampled | yes, after undoing the response | 1.46 / 1.38 dB |
| Momentary frequency picked at 8 kHz without a filter | **no** | fails |
| Frequency through a filter with an unknown high-pass | **no**, below its corner | fails for 30 to 60 ms tones above 0.1 to 0.3 Hz |

## What the unknown detector may be

Own simulator, exact detector as reference; the IQ receiver itself shows 0.3 dB in this noise draw. `scripts/exp_detectors.py`.

| Detector | Loss, 30 ms @ 25 / 60 ms @ 22 dB-Hz | Kind |
|---|---|---|
| Arctangent or CORDIC phase step, any rate | 1.5 / 1.4 | sound |
| Phase-locked loop, 5 to 20 kHz loop | 1.5 to 1.8 / 1.4 to 1.75 | sound |
| Stops at ±150 / ±100 / ±50 / ±20 kHz | 1.7 / 3.4 to 4.7 / 7.4 to 9.3 / 13 to 14 | tested by S2 too |
| **Limiter, delay, product (sine curve)** at 384 / 96 / 24 kHz | **7.6 to 9.7 / 16 to 18 / fails** | never tested by S1 or S2 |
| **XOR quadrature (triangular curve)**, 96 kHz | **12.5 / 15.8** | never tested |
| **I·dQ − Q·dI**, no limiter, or divided by a guarded power | **19 dB to total failure** | never tested |

The last three do not saturate. They fold or shrink large steps, so a noise click no longer adds one whole turn. S2's question Q2 ("does the discriminator saturate?") and S1's plan would both
pass such a chip on paper. They are ordinary, cheap FM detectors.

Driven through **S2's own complete receiver** (`scripts/probe_s2.py detector` and `linear`):

| Text, whole exchange | Arctangent | PLL | Sine, 192 kHz | Sine, 24 kHz | Stops at ±50 kHz |
|---|---|---|---|---|---|
| LRD-M 30 ms, 24 dB-Hz | 100 % | 100 % | **0 %** | **0 %** | 95 % |
| LRD-M 30 ms, 34 dB-Hz | | | 90 % | | |
| **LRD-L**, 31 dB-Hz | 100 % | 100 % | **100 %** | **100 %** | |

So LRD-M behind a sine detector needs 34 dB-Hz, worse than LRD-L. **LRD-L did not care which of these it was** (XOR and unlimited product detectors were not run with it). That makes LRD-L the only candidate whose gain does not rest on the unknown.

## Conditions, one by one

| # | Condition for LRD-M | Status |
|---|---|---|
| P-1 | The detector keeps the area of a click (one turn) | **UNKNOWN**. No document gives the FD6818's detector |
| P-2 | No unknown high-pass above about 0.1 Hz (30 ms) between detector and samples | upstream saw a flat response to 10 Hz (+0.8 dB) and nothing to about 6 Hz, on one radio. Below that UNKNOWN. A coupling capacitor would be fatal unless its corner is known |
| P-3 | **No DC notch at intermediate frequency on the tones** | **UNKNOWN, and not mentioned by S1 or S2.** See below |
| P-4 | **Transmitted deviation close to what the receiver assumes** | **contradicted by upstream's own measurement.** See below |
| P-5 | AFC off or able to be switched off | set-up B writes `0x73 = 0x6681`, which by the BK4819's register map is AFC **on**, ±550 Hz. Set-up A never writes it. Whether bit 4 does what it does on the BK4819: UNKNOWN |
| P-6 | Audio level not clipping on noise | rebuilt phase stands a rail at ±5.65 kHz (none lost), not at ±4 kHz (4 to 5.8 dB). Upstream: noise "reaches full scale with the reset AF gain". The gain word in use must be read and recorded |
| P-7 | No automatic level control acting on noise clicks | S2's assumption A3 says there is none. On the BK4819 register 0x4B governs one; the DM-32UV driver never writes 0x4B, so its state is the chip's default. UNKNOWN |
| P-8 | Scale known to 2 % (60 ms) or 5 % (30 ms) | 5.7 to 6.0 counts/Hz seen on one radio: ±2.6 % already. Needs a value per radio or a receiver that estimates it |
| P-9 | Drift under 3 Hz/s for 25 s at 5 W | upstream saw 2 Hz in 5 minutes, but at the lowest power; also the first burst after idle came back about 400 Hz off. Heating at 5 W not measured |
| P-10 | Phase noise small over 60 ms | plausible for a TCXO synthesizer; not measured |

### P-3: the DC filter of the RF chip

Both digital set-ups write `0x7E = 0xB03F` (upstream `fd6818.c:45`, `fd6818_setup_b.c:37,44`). By the BK4819's register description bits 7 and 6 bypass the transmit and receive DC filters and bits 5:3 are
the bandwidth: both filters are **on, 15 Hz**. That the bandwidth field covers the receive filter is inferred upstream. Register 0x3D, the intermediate frequency, reads 0x2AAB on set-up A (8.46 kHz by the same analogy) and **0 on
set-up B**: zero IF. There the notch lies in the middle of the channel, exactly where a ±100 Hz signal sits when both radios are on frequency.

S2's receiver, a first-order notch on I and Q, 3 dB above its limit (`probe_s2.py notch`, 24 runs a cell):

| | Radios within ±40 Hz | Within ±1000 Hz |
|---|---|---|
| Text 60 ms, 15 Hz notch | 83 % [64, 93] | 100 % |
| Text 60 ms, 60 Hz notch | **42 %** | 88 % |
| Text 30 ms, 15 / 60 Hz notch | 100 / 88 % | 100 / 96 % |

Not fatal for 30 ms tones, 3 dB or more for 60 ms, and **worst when the radios are best aligned**, which nobody would suspect on the bench. Remedy without a register write: tune the receiver 500 Hz off on purpose.

### P-4: the transmitted tones are not where the receiver looks

The deviation is set by one whole-number byte (`hrc7000_air.c`, `scale_byte`): 1820 Hz correspond to the calibrated byte (upstream names values near 74 to 77), so one step is about 25 Hz. D = 100 Hz is **step 4**.
Upstream measured **27.0 Hz a step** at 434 MHz on a radio (`m17.md` 6.3). There "100 Hz" is **108 Hz**. Over calibration bytes 55 to 99 the result lies between 87 and 114 Hz and only 16 % of them are
within 2 % (`scripts/exp_deviation.py`). A tone 8 Hz off a 60 ms filter loses 3.6 dB, 14 Hz off is lost.

S2's unmodified receiver, whole exchange, 30 runs a cell (`probe_s2.py deviation`):

| Sent deviation | 60 ms @ 20.5 | 60 ms @ 22 | 30 ms @ 21 | 30 ms @ 22 |
|---|---|---|---|---|
| 100 Hz (as assumed) | 92 to 94 % | 99 to 100 % | 91 to 93 % | 100 % (published) |
| 104 Hz | 67 % | 100 % | 93 % | 100 % |
| **108 Hz** | **0 of 30** | 57 % | 70 % | 97 % |
| 108 Hz, receiver told so | 93 % | 100 % | 97 % | 100 % |

S1 names the step size (`SIGNAL_CHAIN.md`); S2 tested a wrong *receive* scale but never a wrong *transmitted* deviation, and says the choice of D is free. This is a repairable design fault, not a physical limit: the receiver
must know or estimate the tone spacing. A larger D does not help, since the error stays up to ±13 Hz.

## Noise alone cannot validate the receiver

`scripts/exp_noise_test.py`: noise spectra and the area of isolated clicks after the audio filter are the same, within 0.15 dB and 2 %, for a sound detector and for one that stops at ±50 kHz and destroys LRD-M. Also in
principle: a slow random walk added to the phase of pure noise changes nothing one can see without a phase reference. Noise recordings **can falsify** (a high-pass, clipping, a coarse sine detector) and
set the scale of P-6. They **cannot confirm**. That needs a carrier: [VALIDATION_PLAN.md](VALIDATION_PLAN.md).

## Separation asked for

| | |
|---|---|
| Demonstrated (mathematics and simulation, twice independently) | rebuilt phase works 20 dB under threshold behind an ideal phase-step detector |
| Demonstrated on a radio (upstream, one or two units) | flat response 10 Hz to 3 kHz; held level droops under 0.2 % in 300 ms on **transmit**; four levels, repeated symbols |
| Possible | that the FD6818 has such a detector: many digital chips of its class do |
| Assumed | its audio response below 6 Hz, scale, no level control, no IF notch, AFC removable |
| Unknown | P-1, P-3, P-5, P-7, P-9, P-10 |
