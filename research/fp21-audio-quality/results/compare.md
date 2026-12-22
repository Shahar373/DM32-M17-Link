# Paired differences per clip (95 % bootstrap interval over clips)

An interval that contains 0 means this run cannot tell the two apart. CER in percentage points.

| condition vs baseline | dSTOI (16) | dCER he (8) | dCER en (8) |
|---|---:|---:|---:|
| float_encoder vs current | +0.003 [-0.001, +0.007] | -4.9 [-7.7, -1.8] | -0.2 [-1.3, +1.1] |
| dm32_to_dm32 vs current | -0.006 [-0.009, -0.004] | -3.0 [-8.1, +1.7] | +0.6 [-0.8, +2.2] |
| pf_off vs current | +0.019 [+0.015, +0.022] | -0.7 [-3.9, +2.0] | +0.6 [+0.0, +2.0] |
| pf_strong vs current | -0.026 [-0.029, -0.022] | +0.6 [-3.7, +4.9] | +2.3 [+0.0, +4.8] |
| post_eq_warm vs current | -0.000 [-0.001, +0.001] | -0.9 [-4.5, +2.1] | +0.8 [+0.0, +2.7] |
| post_eq_presence vs current | -0.000 [-0.001, +0.000] | -1.9 [-5.6, +1.6] | +0.0 [+0.0, +0.0] |
| post_agc vs current | -0.028 [-0.041, -0.016] | +0.6 [-5.6, +7.8] | -0.4 [-1.0, +0.0] |
| post_denoise vs current | -0.002 [-0.004, +0.001] | +3.7 [-0.4, +8.9] | +1.6 [-0.6, +4.4] |
| post_rnnoise vs current | -0.017 [-0.052, +0.010] | +10.3 [+4.2, +19.6] | +11.3 [+0.2, +31.2] |
| pre_eq_presence vs current | -0.001 [-0.004, +0.003] | -3.6 [-7.9, +1.1] | +0.4 [-0.8, +1.6] |
| pre_rnnoise vs current | +0.016 [-0.005, +0.032] | +1.5 [-5.5, +10.1] | +1.7 [+0.0, +3.9] |
| pre_denoise vs current | +0.010 [+0.006, +0.015] | +9.7 [+0.7, +21.9] | -0.4 [-1.9, +1.0] |
| mbe_2400 vs current | -0.008 [-0.021, +0.006] | +6.0 [-4.1, +21.0] | +1.2 [-1.1, +4.2] |
| imbe_4400 vs current | +0.008 [-0.006, +0.022] | -5.6 [-11.9, +0.6] | +0.8 [-0.4, +2.0] |
| codec2_1600 vs current | -0.037 [-0.044, -0.031] | +27.9 [+17.9, +39.8] | +8.3 [+3.0, +14.9] |
| opus_6k vs current | +0.011 [+0.001, +0.022] | +4.1 [-3.8, +13.3] | +0.0 [-1.7, +1.5] |
| opus_12k vs current | +0.123 [+0.104, +0.144] | -11.4 [-19.0, -5.2] | -0.8 [-2.1, +0.0] |
| noisy_float_encoder vs noisy_current | +0.005 [+0.001, +0.009] | +1.5 [-2.0, +5.0] | -2.1 [-8.7, +2.7] |
| noisy_mbe_2400 vs noisy_current | -0.008 [-0.017, +0.001] | +6.9 [+0.8, +14.0] | -7.8 [-21.8, +5.1] |
| noisy_pre_denoise vs noisy_current | +0.008 [+0.003, +0.013] | -1.3 [-8.6, +3.8] | -2.1 [-8.5, +2.8] |
| noisy_post_denoise vs noisy_current | -0.004 [-0.007, -0.001] | +1.7 [-0.8, +4.2] | +2.5 [-4.8, +9.7] |
| noisy_pre_rnnoise vs noisy_current | -0.091 [-0.183, -0.015] | +8.2 [+0.0, +17.2] | +140.4 [-4.2, +433.5] |
| noisy_post_rnnoise vs noisy_current | -0.203 [-0.321, -0.094] | +12.5 [+5.0, +21.5] | +14.0 [-1.6, +32.4] |
