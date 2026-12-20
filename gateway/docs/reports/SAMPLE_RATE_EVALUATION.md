# Common sample-rate evaluation: 1.0 vs 1.2 MS/s

**Label: SYNTHETIC / HOST. No radio, no Pluto, no RF was involved.** Nothing here shows that either rate works (or is
better) on the ADALM-PLUTO. It only shows how the existing modulation and demodulation code behaves at both rates.

Operator order of investigation: **A)** one common 1.2 MS/s (250 samples/symbol, integer ratio 25 to 48 kHz),
**B)** one common 1.0 MS/s, **C)** separate RX/TX rates only if physical evidence requires it. Separate RX/TX rates are
therefore *not* a production requirement and the gateway keeps a single `sample_rate` (the AD936x shares one rate anyway).

## Method (reproducible: `tests/lab/eval_sample_rate.py`, data: `sample_rate_eval.json`)
- Modulate a known M17 frame with `M17Modulator`, add noise and a carrier-frequency offset (CFO), demodulate with both
  receivers (`baseline` Decoder and `modem` ModemReceiver), count decodes. 30 trials per cell, 192 cells.
- Rates 1.0 and 1.2 MS/s; LO offset 50 kHz and 100 kHz; CFO -5000, 0 and +3600 Hz; carrier amplitude 0.3.
- Noise sigma is defined at 1 MS/s and scaled by sqrt(rate/1e6), so both rates see the **same noise power density**
  (an unscaled sweep would favour the higher rate by giving it a lower in-band density).
- Counts are out of 30: the binomial scatter near 50 % is about ±9 trials, so differences of a few trials are noise.

## Results (decoded out of 30; LO offset 50 kHz, selected rows)
| CFO | receiver | rate | s=0.7 | 0.8 | 0.9 | 1.0 | 1.1 | 1.2 |
|---|---|---|---|---|---|---|---|---|
| 0 | baseline | 1.0 | 28 | 25 | 17 | 7 | 2 | 0 |
| 0 | baseline | 1.2 | 30 | 25 | 17 | 10 | 3 | 0 |
| 0 | modem | 1.0 | 28 | 28 | 24 | 15 | 10 | 2 |
| 0 | modem | 1.2 | 30 | 27 | 23 | 16 | 8 | 3 |
| +3600 | baseline | 1.0 | 23 | 11 | 1 | 0 | 0 | 0 |
| +3600 | baseline | 1.2 | 26 | 16 | 5 | 0 | 0 | 0 |
| +3600 | modem | 1.0 | 28 | 26 | 24 | 17 | 5 | 0 |
| +3600 | modem | 1.2 | 30 | 29 | 22 | 16 | 9 | 2 |
| -5000 | baseline | 1.0 / 1.2 | 1 / 0 | 0 | 0 | 0 | 0 | 0 |
| -5000 | modem | 1.0 | 30 | 23 | 18 | 14 | 4 | 0 |
| -5000 | modem | 1.2 | 30 | 28 | 22 | 14 | 6 | 1 |

At sigma 0.05 every cell decoded 30/30. The full table (including LO offset 100 kHz) is in `sample_rate_eval.json`.

CPU per second of audio (mean over all cells, single core of the build host, not a Pi): baseline 0.073 (1.0) / 0.076 (1.2);
modem 0.090 (1.0) / 0.099 (1.2). Median carrier-offset error: 22-31 Hz at both rates, with no systematic difference.

## Findings
1. **Neither rate is materially better.** 1.2 MS/s is equal or a few trials higher in most noisy cells, but the gaps are
   inside the binomial scatter; there is no cell where 1.0 is clearly better. No decode failure appears at either rate for
   clean signals (including CFO +3600 Hz, the operator's per-unit TX correction).
2. **The receiver matters far more than the rate.** The baseline decoder does not tolerate a -5 kHz CFO at all in this
   synthetic setup (<= 1/30) while the ModemReceiver does; with +3600 Hz the modem is clearly ahead in noise. This supports
   the opt-in modem profile and is independent of the rate choice.
3. **Cost:** 1.2 MS/s costs about 4-10 % more CPU than 1.0 MS/s. Not measured on the Pi 5.
4. **Integer ratio** (1.2 MS/s = 25 x 48 kHz, 250 samples/symbol) is a software convenience (exact resampling,
   no fractional symbol timing); the synthetic data show no decode penalty for the fractional 208.33 samples/symbol at 1.0 MS/s.
5. The lab's separate RX 1.0 / TX 1.2 MS/s values are historical. The timing finding stands: 1100 ms of the 1669 ms lab
   TX function are intentional `sleep` calls, so sample-rate switching cannot be blamed for the whole delay
   (see `docs/integration/HALF_DUPLEX_TIMING.md`).

## Recommendation (software only)
- Keep **one** `sample_rate` for RX and TX; do not add separate RX/TX rates (order C is not justified by any evidence).
- A (1.2 MS/s) is acceptable in software and the integer ratio is attractive, but there is no synthetic reason to prefer it
  over B (1.0 MS/s), which is the rate with hardware evidence in the lab report (RX at 1 MS/s). The oldsdr profile therefore
  stays at 1000000 until an operator A/B on the Pluto shows a measured difference.
- Hardware A/B to request (operator work, not performed here): run RX-only at 1.0 and 1.2 MS/s with the same gain and
  LO offset, compare decode rate, `afc.offset_total_hz`, dropped IQ buffers and CPU on the Pi 5; only then change the profile.

## Limits
Synthetic AWGN only (no fading, no adjacent-channel interferer, no ADC clipping, no Pluto filter edge, no AGC); amplitude and
noise are not calibrated to a real receiver; CPU numbers are from a different host than the Pi.
