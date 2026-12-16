# Phase 22B.5 Codec 2 1600 investigation (HOST; SYNTHETIC inputs)

## Silence hiss (RMS dBFS, seconds 2-10 mean)

| backend / mode / input | mean RMS s2-10 | peak | centroid Hz |
|---|---|---|---|
| radio-fx_1600_digital_silence | -63.7 | -30.7 | 293.0 |
| radio-fx_1600_floor_-70dBFS | -70.8 | -30.7 | 706.0 |
| radio-fx_3200_digital_silence | -73.4 | -61.4 | 198.0 |
| radio-fx_3200_floor_-70dBFS | -72.5 | -56.2 | 692.0 |
| reference_1600_digital_silence | -64.4 | -49.6 | 308.0 |
| reference_1600_floor_-70dBFS | -71.3 | -54.1 | 690.0 |
| reference_3200_digital_silence | -72.2 | -57.2 | 229.0 |
| reference_3200_floor_-70dBFS | -72.5 | -55.8 | 642.0 |
| ref-pinned_1600_digital_silence | -64.4 | -49.6 | 308.0 |
| ref-pinned_1600_floor_-70dBFS | -71.3 | -54.1 | 690.0 |
| ref-pinned_3200_digital_silence | -72.2 | -57.2 | 229.0 |
| ref-pinned_3200_floor_-70dBFS | -72.5 | -55.8 | 642.0 |

## Saturation (decoder output vs input peak)

| input peak dBFS | radio-fx 3200 out peak / FS samples | radio-fx 1600 out peak / FS samples | reference 3200 out peak / FS samples | reference 1600 out peak / FS samples | ref-pinned 3200 out peak / FS samples | ref-pinned 1600 out peak / FS samples |
|---|---|---|---|---|---|---|
| -12 | -8.73 / 0 | -7.18 / 0 | -9.14 / 0 | -7.57 / 0 | -9.14 / 0 | -7.57 / 0 |
| -11 | -7.83 / 0 | -5.84 / 0 | -8.24 / 0 | -6.2 / 0 | -8.24 / 0 | -6.2 / 0 |
| -10 | -6.54 / 0 | -5.62 / 0 | -7.11 / 0 | -5.92 / 0 | -7.11 / 0 | -5.92 / 0 |
| -9 | -5.57 / 0 | -3.61 / 0 | -6.02 / 0 | -4.44 / 0 | -6.02 / 0 | -4.44 / 0 |
| -8 | -4.72 / 0 | -3.44 / 0 | -5.12 / 0 | -3.85 / 0 | -5.12 / 0 | -3.85 / 0 |
| -7 | -4.01 / 0 | -2.27 / 0 | -4.15 / 0 | -2.88 / 0 | -4.15 / 0 | -2.88 / 0 |
| -6 | -3.26 / 0 | -0.95 / 0 | -3.56 / 0 | -1.52 / 0 | -3.56 / 0 | -1.52 / 0 |
| -5 | -1.8 / 0 | -0.28 / 0 | -1.89 / 0 | -0.9 / 0 | -1.89 / 0 | -0.9 / 0 |
| -4 | -0.78 / 0 | -0.0 / 3 | -1.27 / 0 | -0.97 / 0 | -1.27 / 0 | -0.97 / 0 |
| -3 | -0.0 / 1 | -0.0 / 14 | -0.77 / 0 | -0.78 / 0 | -0.77 / 0 | -0.78 / 0 |
| -2 | -0.0 / 49 | -0.0 / 62 | -0.77 / 0 | -0.77 / 0 | -0.77 / 0 | -0.77 / 0 |
| -1 | -0.0 / 153 | -0.0 / 169 | -0.83 / 0 | -0.83 / 0 | -0.83 / 0 | -0.83 / 0 |
| 0 | -0.0 / 229 | -0.0 / 247 | -0.79 / 0 | -0.79 / 0 | -0.79 / 0 | -0.79 / 0 |

## Repeatability (fresh codec, same input)

| backend mode | bits identical | PCM identical | max PCM diff |
|---|---|---|---|
| radio-fx_1600 | True | True | 0 |
| radio-fx_3200 | True | True | 0 |
| reference_1600 | True | False | 3235 |
| reference_3200 | True | False | 2530 |
| ref-pinned_1600 | True | False | 3235 |
| ref-pinned_3200 | True | False | 2530 |

## Fixed-point encoder vs reference encoder (frames, fx shifted by its one-frame delay)

- 1600: 425 of 856 frames identical (49.65 %)
- 3200: 1048 of 1706 frames identical (61.43 %)
