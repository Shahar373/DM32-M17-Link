# Codec 2 1600 vs 3200 (Phase 22A.1 / 22A.5)

Evidence: **HOST**, inputs **SYNTHETIC** unless marked. Full tables: `research/audio-lab/results/codec_comparison.md`
(and `.json`); reproduce with `python research/audio-lab/run_studies.py comparison`.

## What the two modes are

| | 3200 | 1600 |
|---|---|---|
| Frame | 20 ms, 64 bit | 40 ms, 64 bit |
| Bytes per second | 400 | 200 |
| Per M17 stream frame (16 B) | 2 voice frames | 1 voice frame + 8 B data (text, position, status) |
| Lab algorithmic latency (reference / radio-fx) | 40 / 60 ms | 60 / 100 ms |
| Radio cost (from the audit; different categories) | c2fx decode 14.7 ms avg per 20 ms (third-party HARDWARE) | c2x1600 decode timing on the radio unresolved (K1) |

## Objective comparison (mean over 8 synthetic speech items)

| Backend | Mode | STOI ↑ | LSD dB ↓ | Envelope r ↑ |
|---|---|---|---|---|
| reference (float) | 3200 | 0.871 | 8.17 | 0.962 |
| reference (float) | 1600 | 0.850 | 8.32 | 0.933 |
| radio-fx (c2fx / c2x1600) | 3200 | 0.865 | 8.21 | 0.958 |
| radio-fx (c2fx / c2x1600) | 1600 | 0.844 | 8.34 | 0.928 |

On Codec 2's own sample recordings (LOCAL-REFERENCE-SAMPLE: real speech, LGPL test vectors used locally, not
redistributed), STOI:

| Sample | ref 3200 | ref 1600 | fx 3200 | fx 1600 |
|---|---|---|---|---|
| hts1a | 0.925 | 0.899 | 0.930 | 0.909 |
| hts2a | 0.880 | 0.851 | 0.877 | 0.846 |
| kristoff | 0.792 | 0.757 | 0.815 | 0.779 |
| ve9qrp_10s | 0.857 | 0.812 | 0.855 | 0.813 |

Noise (SYNTHETIC, STOI against the input): office 10 dB SNR 0.744 / 0.705 (3200 / 1600, reference); outdoor 5 dB
0.710 / 0.650. 1600 loses more in noise than in quiet.

## Reading these numbers

- **3200 is consistently a little better than 1600** (ΔSTOI ≈ +0.02 to +0.045; smoother loudness contour). The gap
  widens in noise. This matches the repository's earlier results (`research/codec2/results/quality.json`: 0.864 vs
  0.822) and the general understanding of the two modes.
- **The radio's fixed-point code tracks the float reference closely** (|ΔSTOI| ≤ 0.025 per item; on real-speech samples
  sometimes slightly higher). Objective metrics do not separate them; listening might.
- **SI-SDR is strongly negative (−13 to −66 dB) for every run.** Codec 2 transmits a spectral envelope, pitch and
  voicing, not a waveform, and synthesises phase. Waveform metrics are the wrong tool; they are shown only to make
  this point (see [QUALITY_METRICS.md](QUALITY_METRICS.md)).
- Synthetic vowels are not speech. The real-speech rows above and the owner's own recordings (Hebrew script:
  [RECORDING_SCRIPT_HE.md](RECORDING_SCRIPT_HE.md)) are what to listen to.

## What to expect to hear (plain language)

- **3200**: clearly understandable, "buzzy" or slightly robotic voice, a little muffled, background noise turns into
  a warbling texture. Speaker identity mostly recognisable.
- **1600**: same character but rougher: more "underwater"/vocoder sound, fast syllables smear, consonants (s, f, t)
  less crisp, noise makes it noticeably worse. Still intelligible in quiet conditions.
- **Both**: music, tones and non-speech sound bad (the codec models one voice). Very loud or clipped input sounds harsh;
  very quiet input loses detail.

## Recommendation (HOST evidence only)

Prefer 3200 for voice-only use; use 1600 when the 8 B/frame data channel is needed (messages, position). Confirm by
listening to the owner's own Hebrew recordings in the lab, and on the radio only through the plan in
[HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md).
