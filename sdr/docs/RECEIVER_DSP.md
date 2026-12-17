# Receiver DSP: design and measurements

**Labels:** every number on this page is SYNTHETIC (generated IQ, `m17link_sdr.channel`). It was measured on HOST x86_64
at commit `98bf8d4` of `feature/sdr-modem`, with campaign seed 2026. Nothing here is an RF, Raspberry Pi or calibrated
measurement.

## 1. What was there, and what was added

The existing receive chain is in the C core (`core/src/m17_iq.c`, `m17_rx.c`), driven by `m17link_sdr.decoder.Decoder`:

- tune and decimate;
- a fixed channel filter (8 kHz one-sided);
- FM discriminator;
- RRC matched filter at 48 kS/s;
- least-squares sync fit, which also measures the residual frequency offset;
- soft Viterbi decoding.

That chain is not changed on this branch.

`m17link_sdr.modem_rx.ModemReceiver` sits in front of it as a drop-in replacement (same constructor arguments, same
callbacks):

| Part | What it does | Why |
|---|---|---|
| Spectral front end | 4 ms FFT segments; noise floor from the median outside the search window | measurements without a second pass |
| Per-bin background | learned while idle over the AFC window (±(6 + 8) kHz) | energy that was there before a burst does not pull the estimate (A10) |
| AFC | 2 energetic segments start acquisition. The estimate is the centroid of the whitened excess over the first 16 ms. The burst is de-rotated from its first sample, using a 32 ms look-ahead. | baseline loses everything at \|CFO\| ≥ 5 kHz |
| Hold and release | the estimate is held for the whole burst. Any locked frame (sync, packet frame, valid LSF, trusted stream frame) counts as lock. Without lock, it re-estimates every 200 ms, at most three times, then adopts the energy as background. Release comes after 120 ms of quiet. | a held correction never changes inside a frame (A11) |
| Channel filter | 6 kHz in place of 8 kHz | about 0.5–1 dB near threshold (section 3) |
| CFO report | `cfo_total_hz` = the correction in effect for that event's samples + the decoder's residual | p95 error ≤ 113 Hz (section 4) |
| Measurements | channel level, floor, CNR estimate, clipping, DC | telemetry and channel activity |

The AFC range is ±8 kHz, limited to `rate/2 − |offset| − 7 kHz`. There is no default frequency correction (`prior_cfo_hz` = 0).
The +3600 Hz seen once on one Pluto is not a default.

## 2. Success criterion

A trial succeeds only if the **exact UTF-8 payload** is decoded. A wrong payload (CRC passes but text differs) is
counted separately. **Every sweep in the campaign had 0 wrong payloads.** Each point has n = 100 trials unless noted.
The plots show 95 % Wilson intervals. At n = 100 the interval half-width near 50 % is about ±0.10, so differences
below about 0.1 at one point are not significant on their own.

## 3. Before and after (baseline = `Decoder`, modem = `ModemReceiver`)

### Sensitivity, 250 kS/s, short English text

| CNR (dB, 12.5 kHz) | baseline | modem |
|---|---|---|
| 4 | 0.00 | 0.09 |
| 5 | 0.16 | 0.35 |
| 6 | 0.46 | 0.61 |
| 7 | 0.71 | 0.81 |
| 8 | 0.86 | 0.91 |
| 9 | 0.98 | 0.98 |
| ≥ 10 | 1.00 | 1.00 |

Long Hebrew text: 0.02 → 0.30 at 5 dB, 0.36 → 0.56 at 6 dB, 0.66 → 0.80 at 7 dB.
1 MS/s (n = 50): 0.10 → 0.30 at 5 dB, 0.36 → 0.54 at 6 dB, 0.66 → 0.76 at 7 dB.
The gain is about 0.5–1 dB at the 50–80 % points. The rest is lost in the non-coherent FM discriminator; integration
proposal P2 covers that.

### Channel filter (modem with AFC)

| CNR | 8 kHz | 6 kHz (default) | 5 kHz |
|---|---|---|---|
| 4 | 0.00 | 0.06 | 0.11 |
| 5 | 0.14 | 0.35 | 0.40 |
| 6 | 0.55 | 0.60 | 0.52 |
| 7 | 0.73 | 0.83 | 0.83 |
| 8 | 0.92 | 0.93 | 0.94 |

6 kHz was chosen over 5 kHz because 5 kHz leaves no margin for the residual offset after the AFC.

### Carrier frequency offset

| CFO (Hz) | CNR 8: baseline | CNR 8: modem | CNR 12: baseline | CNR 12: modem |
|---|---|---|---|---|
| 0 | 0.91 | 0.93 | 1.00 | 1.00 |
| ±2000 | 0.85–0.87 | 0.93–0.94 | 1.00 | 1.00 |
| ±3600 | 0.55–0.58 | 0.91–0.93 | 0.98 | 1.00 |
| ±5000 | 0.00 | 0.94–0.95 | 0.84 | 1.00 |
| 6000 | — | — | 0.00 | 1.00 |
| ±7000 | 0.00 | 0.96 | 0.00 | 1.00 |
| 8000 | — | — | 0.00 | 1.00 |

This is the main result. With a Pluto that is several kHz off, the baseline decodes nothing and the modem decodes as
if there were no offset.

### Other impairments (modem vs baseline)

| Impairment | Result |
|---|---|
| Sample-rate offset ±200…±2000 ppm, CNR 10 (n=50) | 0.94–0.98 vs 0.88–0.98 |
| Rayleigh fading 0.5–50 Hz, CNR 15 | 0.65–0.90 vs 0.57–0.90 (KNOWN_ISSUES S3) |
| Rician K = 10 dB, 1–50 Hz, CNR 12 (n=50) | 0.98–1.00 vs 0.98 |
| Multipath 10/50 µs | 1.00 both |
| Multipath 100 µs at −3 dB | 0.90 vs 0.86 |
| Multipath 200 µs | 0.00 both (S4) |
| Adjacent noise-FM at 12.5 kHz, 0–30 dB above | 1.00 both |
| Adjacent noise-FM, 40 dB above | 0.96 vs 0.92 |
| Adjacent M17 at 12.5 kHz, 0–30 dB above | 1.00 both |
| Co-channel tone 300 Hz, −20…0 dB | 1.00 both |
| Payload dropout 1 / 2 / 5 / 10 / 20 ms | 0.96 / 0.90 / 0.72 / 0.04 / 0.00 vs 0.96 / 0.90 / 0.70 / 0.10 / 0.00 (S5) |
| DC offset 0.05+0.05j / 0.3 / 0.5 full scale, CNR 10 (n=33) | 0.97 / 1.00 / 1.00 vs 1.00 (see below) |
| IQ imbalance up to 3 dB and 5°, clipping, phase noise up to 10° rms | 1.00 both |
| Chunk size 7, 64, 4096 and 65536 samples, and variable | 1.00 both, identical text |
| Text corpus: 15 texts (Hebrew, emoji, frame boundaries 23/24 bytes, maximum length) | 1.00 both |

Notes:

- **DC offset 0.05+0.05j:** the modem missed 1 of 33. That is within the interval of its CNR 10 rate (0.99–1.00); no
  mechanism was found. The DC spur is 50 kHz from the channel, outside the AFC window.
- **10 ms dropout:** 0.04 vs 0.10 at n = 50 is not significant (the Wilson intervals overlap).
- The `long_mixed` text was 0.95 (1 of 20) before fix A11 and is now 1.00.

## 4. Estimators (`results/estimators/estimators.json`, 30 trials per point)

| CNR (dB) | CNR estimate: p95 error | CFO total: p95 error | AFC alone: p95 error |
|---|---|---|---|
| 6 | 0.2–0.3 dB | 89–113 Hz | 700–915 Hz |
| 8 | 0.2–0.26 dB | 70–99 Hz | 418–585 Hz |
| 10 | 0.2 dB | 62–80 Hz | 393–482 Hz |
| 15 | 0.1–0.2 dB | 39–47 Hz | 248–324 Hz |
| 20–30 | 0.1 dB | 22–38 Hz | 228–319 Hz |

Each row covers three offsets: 0, +3600 and −6000 Hz. The AFC is coarse on purpose; the decoder's sync fit measures the
remainder. `cfo_total_hz` is the value to use for calibration (SDR-PL-05). The mean CNR-estimate error is between −0.14 and
0 dB.

## 5. Regression tests that guard this

`sdr/tests/test_modem_core.py` covers the following. The last three each failed on the code before their fix.

- AFC at ±7000, ±5000 and 3600 Hz;
- no hidden prior correction;
- damaged transmissions never accepted;
- noise gives no messages;
- adjacent-channel pull (A10);
- `cfo_total_hz` at message time (seed 15011);
- no re-estimation during a long transmission (A11, seed 581647300).

## 6. Reproduce

```bash
PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/run_sweeps.py --trials 100
```

```bash
PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/estimators.py
```

Each trial's seed is in `trials.csv`. The same command on the same build gives the same numbers.
