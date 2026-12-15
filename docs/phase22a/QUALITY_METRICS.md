# Quality measurements and their limits (Phase 22A.5)

Implemented in `tools/audio-lab/audiolab/metrics.py`; every track in the lab and in exported reports carries them.
**None is a listening test. No MOS is claimed anywhere in this phase.**

## Per-signal descriptors

| Metric | Definition | Use / limit |
|---|---|---|
| RMS level, active RMS | dBFS over all samples / over 20 ms frames 6 dB above the noise floor | Loudness proxy; not perceived loudness (no weighting) |
| Peak | max abs sample, dBFS | Headroom check |
| Clipping % / clipped runs | samples ≥ 0.999 FS; runs of ≥ 3 such samples | A run means real clipping; isolated full-scale samples may be legitimate |
| DC offset | mean | > 0.01 flagged |
| Speech level / noise floor | 95th / 10th percentile of 20 ms frame levels | Descriptive |
| **SNR estimate** | speech level − noise floor (dB) | **Descriptive only**: no clean reference; pauses and codec comfort noise change it. Codec outputs often show a *higher* estimate because Codec 2 silences pauses |
| Dynamic range | 99th − 5th percentile of frame levels | Descriptive |
| Silence % | frames below −60 dBFS | Silence behaviour |
| Band energy, spectral centroid | energy share in 0–300, 300–1k, 1–2k, 2–3.4k, 3.4–4k Hz | Spectral balance; the synthetic voice is bass-heavy |
| Waveform envelope, spectrogram | min/max per pixel; 256-point STFT in dBFS | Visual inspection |
| Duration, frames, decode failures, timing, latency | from the codec run | Exact |

## Comparisons (processed vs original, after delay alignment)

| Metric | What it measures | Suitability for Codec 2 |
|---|---|---|
| **STOI** (Taal et al. 2011; implemented here in NumPy, 10 kHz, 15 third-octave bands, 384 ms segments) | correlation of short-time band envelopes → intelligibility proxy, 0..1 | **The most useful single number here**, but designed for noisy/processed speech, not vocoders; insensitive to the "robotic" quality; saturates around 0.85–0.95 for clean codec speech. The implementation was checked against its defining properties (identity = 1.000, monotone with noise: 0.965 / 0.770 / 0.500 at 3 noise levels), not against a reference implementation (pystoi needs SciPy, not used) |
| **LSD** (log-spectral distance, 300–3400 Hz, active frames) | mean RMS dB difference of 256-pt power spectra | Sensitive to spectral envelope errors **and to any level change** (normalising or AGC raises LSD even when speech improves). Compare only at equal level |
| **Envelope correlation** | correlation of 10 ms RMS contours | Timing/loudness agreement; blind to timbre |
| **SI-SDR** | scale-invariant signal-to-distortion ratio | **Not meaningful for parametric codecs**: Codec 2 does not preserve phase, so SI-SDR is −13 to −66 dB even for good output. Shown in the UI only to make that point |
| Level change | output − input RMS dB | Codec gain behaviour |

Not used, and why:
- **PESQ / POLQA**: licensed (ITU-T P.862 / P.863 implementations carry patent/licence terms); POLQA is commercial.
- **ViSQOL**: Apache-2.0 but a large C++/Bazel build — against "no manual compilation"; a candidate for a later desktop
  study.
- **DNSMOS / NISQA / other neural MOS predictors**: need model downloads and are trained on other conditions;
  presenting their output as "MOS" would be misleading.
- **MOS**: requires a validated listening test (ITU-T P.800: listener panel, randomisation, anchors). Not done.

## How to use them

1. Treat a ΔSTOI below ~0.01 as noise of the metric, not a difference.
2. Use STOI and envelope correlation to rank *conditions* (noise, level, processing), then **listen** to confirm.
3. Never compare LSD between tracks of different loudness.
4. For a decision that matters (codec default, firmware processing), run a small blind A/B with the owner and at
   least two other listeners on real Hebrew recordings (procedure: [HARDWARE_VALIDATION_PLAN.md §4](HARDWARE_VALIDATION_PLAN.md)).
