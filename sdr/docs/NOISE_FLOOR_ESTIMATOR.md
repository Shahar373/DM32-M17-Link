# Passband-aware noise-floor estimator

Branch `feature/sdr-passband-noise-floor`. Labels: **SYNTHETIC** (a model of a receiver-filtered capture,
`m17link_sdr/rxfilter.py`) and **HOST** (timing on a development machine). Nothing here is a hardware result:
**real occupied-channel detection and continuous half-duplex operation with the new estimator are NOT verified on hardware.**

## 1. The field failure (operator measurement, HARDWARE)

Pi 5 + Pluto Rev.C, 1 MS/s, channel 431.850 MHz, LO 431.800 MHz (channel +50 kHz from the LO), RX gain 73 dB,
slow_attack. The integrated lab gateway read `OTHER_ACTIVITY busy=True` continuously. 10 s per RF bandwidth,
FFT 4096, Hann, channel ±14 kHz against two references:

| RF BW | wide ref (14–450 kHz) median above ref | local ref (18–35 kHz) | wide >3 dB | local >3 dB |
|---|---|---|---|---|
| 200 kHz | +5.40 dB | −0.13 dB | 100.00 % | 0.04 % |
| 400 kHz | +5.41 dB | −0.08 dB | 99.92 % | 0.00 % |
| 1000 kHz | +1.76 dB | −0.12 dB | 2.74 % | 0.00 % |

Cause: `SpectralFrontEnd` took the median of *every* bin from the AFC window out to 0.45 × rate. Most of those bins are
in the analogue-filter skirt or stop band (noise several dB lower than in the channel), so the floor was
under-estimated and the channel read as occupied for ever. A runtime-only 18–35 kHz mask returned the channel to IDLE
(operator, HARDWARE: Telegram message age 0.2 s, DRY RUN, no RF), but that mask was not shown to detect real
occupancy, and 18–35 kHz is itself where the next-adjacent M17 channel (±25 kHz) sits.

## 2. What the new estimator does (`modem_rx.PassbandReference`)

1. **Narrow bands, not one median.** The spectrum beside the AFC window (guard 4 kHz, out to 160 kHz or 0.45 × rate)
   is cut into ≥2 kHz bands; each band's level is a median of its bins (a CW tone or the LO spike spoils one band, not
   the level), smoothed over ~16 segments while the channel is quiet.
2. **Usable passband, per side.** Walking outward, a band 2 dB or more below the inner level (the 20th percentile of
   the first 16 bands) is skirt: two in a row stop the walk. A band 1.5 dB or more above it is interference (adjacent
   channel, carrier, LO spike) and is skipped, not used. The two sides are treated separately, so an asymmetric
   passband (channel not at the LO) works.
3. **Prediction at the window.** A weighted fit (linear, or quadratic with ≥12 two-sided bands) of band level against
   frequency, evaluated over the AFC window, gives the expected in-window noise; the per-segment floor is the median of
   the accepted bins times that correction. A sloping or curved passband does not bias it.
4. **Reliability flag.** `floor_reliable=False` when fewer than 24 clean bins or 3 bands/side remain, the two sides
   differ by more than 3 dB (channel on the filter edge), the fit residual exceeds 1.5 dB, or the correction exceeds
   3 dB. The receiver then keeps the original estimate for its own energy decision, and **`ActivityDetector` reads
   UNKNOWN (busy) — never IDLE** — whenever the floor is not reliable (also while a gain change is being relearned).
5. **Gain / AGC.** The Pluto's slow_attack AGC moves all levels together. A reference level more than 4 dB from the
   tracked floor for 3 consecutive segments resets the floor, the AFC background and the held AFC state, and the
   channel reads UNKNOWN for ~0.13 s (`floor_resets` counts these). `ModemReceiver.notify_gain_change()` does the same
   at once when the caller writes a gain. A broadband interferer that raises the whole reference is indistinguishable
   from a gain step and is adopted as noise after the settle time (`floor_resets` makes it visible).
6. Reference bands freeze while a burst is in progress. No threshold changed (3.0 / 1.5 dB); the activity detector
   now needs **2 consecutive energetic segments** (`min_energy_segments=2`, 8 ms) before it counts energy — one noise
   outlier of 4 ms no longer holds the channel busy for the 0.3 s hang.

Select with `ModemReceiver(floor_estimator="passband"|"wide")` (default `passband`; `wide` is the original). The
baseline `Decoder` has no floor and is unaffected; `core/`, `firmware/`, `gateway/` are untouched.

## 3. Results (SYNTHETIC; `results/noise_floor/noise_floor_study.json`, 1 MS/s, channel +50 kHz from the LO)

The model (`rxfilter.py`, order-3 low-pass + −6 dB stop floor + decimation roll-off) makes the original wide
reference read 7 / 4.6 / 1.4 dB low at 200 / 400 / 1000 kHz (operator: 5.4 / 5.4 / 1.8). It reproduces the failure,
not the exact numbers.

**False busy** (share of idle-noise segments called energetic; IDLE share of the activity detector), 8 interference
cases × 3 bandwidths: original `wide` 100 % busy, 0 % IDLE at 200/400 kHz (10–34 % busy at 1000 kHz); runtime
18–35 kHz mask and `passband` both 0 % busy, 100 % IDLE in every case.

**Missed activity** (M17 burst, 400 kHz, 6 bursts per cell, burst called busy):

| interference | CNR | 18–35 kHz mask | passband |
|---|---|---|---|
| adjacent channels at ±25 kHz (+12 dB) | 3 / 6 / 10 dB | 0 / 0 / 0 of 6 | 2 / 6 / 6 of 6 |
| CW at +60 kHz | 3 / 6 / 10 dB | 2 / 6 / 6 | 2 / 6 / 6 |

The fixed mask is blind exactly when a neighbouring channel is occupied; the passband estimator skips those bands.

**Weak-signal decoding and AFC:** identical to the original at every CNR/bandwidth in the study (decoded counts and
median CFO estimate equal), as expected: the estimator only changes the energy decision, not the decoder.

**Gain step ±10 dB:** busy 0.004 s after the step (original: busy for the whole 2 s, last second 100 %).

**Channel on the filter edge** (200 kHz BW, channel +100 kHz or −80 kHz from the LO): `sides_disagree` → UNKNOWN
(conservative), not a false IDLE.

**Cost (HOST, x86_64 dev machine, not a Pi):** 0.059 → 0.078 s of CPU per second of 1 MS/s IQ (+0.019). Measure on
the Pi with `sdr/pi/rx_validate.sh` / `bench` before relying on it.

## 4. Not verified / limits

* No hardware run of the new estimator: occupied-channel detection and continuous half-duplex are pending the
  operator (use `--floor-estimator`-style A/B: construct with `floor_estimator="wide"` to compare).
* The filter model is a model. Real Pluto skirts, DC/LO spikes, IQ images and AGC dynamics may differ; check
  `noise_floor_dbfs`, `floor_reliable`, `floor_reference_bins`, `floor_correction_db`, `floor_resets` in telemetry.
* A broadband interferer that fills the whole reference is not distinguishable from a higher noise floor.
* Persistent `floor_reliable=False` means the capture passband leaves no clean reference around the channel:
  widen the RF bandwidth or move the LO offset; the channel stays UNKNOWN (busy) meanwhile.

Reproduce: `python -m m17link_sdr.noise_floor_study --out results/noise_floor`; tests `sdr/tests/test_noise_floor.py`.

## 5. Follow-up found by the validation tool (`floor_validate`, SYNTHETIC)

Running the same synthetic channel with static gain exposed three problems that the first study (idle noise only) did
not, and which are fixed on the follow-up branch:

1. **AFC hang restarted by noise outliers.** After a burst the AFC releases only after `hang` consecutive quiet
   segments, judged against the 1.5 dB release level. With a per-bin background learned from 8 segments the idle ratio
   has a mean above 1 and a tail above 1.41, so a single outlier restarted the hang and noise alone kept the AFC
   `holding` (floor and reference frozen, channel `OTHER_ACTIVITY`) for seconds. Now a lone energetic segment counts as
   quiet; two in a row restart the hang. Real bursts (continuous energy) are unaffected.
2. **Legacy floor leaking into the tracked floor at start-up.** Until the reference is learned (12 segments) the
   receiver uses the legacy floor; its biased-low value fed the tracked floor EMA, so the channel read busy for ~0.3 s at
   1.2 MS/s. The tracked floor now restarts when the reference first becomes reliable.
3. **Evidence from an unreliable floor lingered.** `ActivityDetector` now ignores energetic segments while
   `floor_reliable` is False, so they cannot hold the channel busy for `hang_s` after the floor becomes reliable.

None changes a threshold. The paired regression gate (`compare --gate`) still passes and no wrong payload is accepted.
With AGC-like gain motion (drop after each burst, slow recovery) the synthetic model does **not** reproduce the
operator's "local reference + AGC: busy after real transmissions"; a real AGC may behave differently, which is what the
operator comparison (`sdr/pi/FLOOR_VALIDATE_HE.md`) is for.
