# Codec comparison (HOST; inputs SYNTHETIC unless marked LOCAL-REFERENCE-SAMPLE)

Environment: {'python': '3.13.18', 'platform': 'Linux-6.18.44-fc-v1782-x86_64-with-glibc2.39', 'machine': 'x86_64', 'processor': 'x86_64', 'numpy': '2.5.5'}

| item | input | backend | mode | STOI | LSD dB | env r | SI-SDR dB | level Δ dB | in peak | out peak | out clip % |
|---|---|---|---|---|---|---|---|---|---|---|---|
| demo_male | SYNTHETIC | reference | 3200 | 0.8801 | 7.64 | 0.9675 | -20.08 | 0.92 | -9.99 | -6.62 | 0.0 |
| demo_male | SYNTHETIC | reference | 1600 | 0.8634 | 7.77 | 0.9386 | -24.24 | 0.39 | -9.99 | -5.37 | 0.0 |
| demo_male | SYNTHETIC | radio-fx | 3200 | 0.8792 | 7.77 | 0.9689 | -19.84 | 1.32 | -9.99 | -6.53 | 0.0 |
| demo_male | SYNTHETIC | radio-fx | 1600 | 0.8623 | 7.87 | 0.9392 | -23.47 | 0.8 | -9.99 | -5.15 | 0.0 |
| female | SYNTHETIC | reference | 3200 | 0.943 | 8.87 | 0.9869 | -19.63 | 1.94 | -9.39 | -5.19 | 0.0 |
| female | SYNTHETIC | reference | 1600 | 0.932 | 8.78 | 0.9796 | -19.19 | 1.83 | -9.39 | -5.46 | 0.0 |
| female | SYNTHETIC | radio-fx | 3200 | 0.9412 | 8.94 | 0.9872 | -25.57 | 2.34 | -9.39 | -4.9 | 0.0 |
| female | SYNTHETIC | radio-fx | 1600 | 0.9292 | 8.83 | 0.9788 | -27.95 | 2.23 | -9.39 | -4.99 | 0.0 |
| slow | SYNTHETIC | reference | 3200 | 0.8936 | 7.46 | 0.9732 | -22.79 | 1.04 | -10.06 | -6.79 | 0.0 |
| slow | SYNTHETIC | reference | 1600 | 0.8643 | 7.63 | 0.9494 | -22.48 | 1.06 | -10.06 | -5.66 | 0.0 |
| slow | SYNTHETIC | radio-fx | 3200 | 0.8941 | 7.54 | 0.9697 | -33.58 | 1.48 | -10.06 | -6.28 | 0.0 |
| slow | SYNTHETIC | radio-fx | 1600 | 0.863 | 7.7 | 0.9504 | -31.8 | 1.48 | -10.06 | -5.13 | 0.0 |
| fast | SYNTHETIC | reference | 3200 | 0.8766 | 7.82 | 0.9683 | -20.3 | 0.54 | -8.45 | -6.45 | 0.0 |
| fast | SYNTHETIC | reference | 1600 | 0.8434 | 8.06 | 0.9112 | -20.82 | 0.98 | -8.45 | -1.88 | 0.0 |
| fast | SYNTHETIC | radio-fx | 3200 | 0.8761 | 7.86 | 0.9727 | -53.36 | 0.95 | -8.45 | -6.27 | 0.0 |
| fast | SYNTHETIC | radio-fx | 1600 | 0.842 | 8.07 | 0.9142 | -37.39 | 1.41 | -8.45 | -2.0 | 0.0 |
| low_volume | SYNTHETIC | reference | 3200 | 0.8812 | 8.16 | 0.9765 | -22.66 | 0.89 | -31.49 | -28.91 | 0.0 |
| low_volume | SYNTHETIC | reference | 1600 | 0.8524 | 8.36 | 0.949 | -25.31 | 0.19 | -31.49 | -26.31 | 0.0 |
| low_volume | SYNTHETIC | radio-fx | 3200 | 0.8845 | 8.08 | 0.9772 | -13.49 | 1.35 | -31.49 | -28.48 | 0.0 |
| low_volume | SYNTHETIC | radio-fx | 1600 | 0.85 | 8.51 | 0.9508 | -13.67 | 0.62 | -31.49 | -26.34 | 0.0 |
| high_volume | SYNTHETIC | reference | 3200 | 0.7171 | 10.49 | 0.8859 | -19.22 | -6.27 | 0.0 | -0.77 | 0.0 |
| high_volume | SYNTHETIC | reference | 1600 | 0.7125 | 10.62 | 0.8702 | -19.19 | -6.57 | 0.0 | -0.77 | 0.0 |
| high_volume | SYNTHETIC | radio-fx | 3200 | 0.6654 | 10.15 | 0.853 | -36.06 | -3.68 | 0.0 | -0.0 | 1.0225 |
| high_volume | SYNTHETIC | radio-fx | 1600 | 0.67 | 10.09 | 0.8205 | -45.05 | -3.83 | 0.0 | -0.0 | 0.99 |
| clipped | SYNTHETIC | reference | 3200 | 0.57 | 16.82 | 0.7526 | -23.79 | -11.91 | 0.0 | -0.78 | 0.0 |
| clipped | SYNTHETIC | reference | 1600 | 0.5737 | 16.83 | 0.783 | -23.91 | -11.89 | 0.0 | -1.02 | 0.0 |
| clipped | SYNTHETIC | radio-fx | 3200 | 0.563 | 17.01 | 0.7351 | -41.76 | -11.41 | 0.0 | -0.0 | 0.0475 |
| clipped | SYNTHETIC | radio-fx | 1600 | 0.5609 | 17.03 | 0.7482 | -39.68 | -11.3 | 0.0 | -0.0 | 0.06 |
| office_10db | SYNTHETIC | reference | 3200 | 0.7437 | 8.79 | 0.9344 | -20.28 | 0.83 | -9.0 | -5.07 | 0.0 |
| office_10db | SYNTHETIC | reference | 1600 | 0.7052 | 8.88 | 0.9001 | -19.0 | 0.64 | -9.0 | -4.65 | 0.0 |
| office_10db | SYNTHETIC | radio-fx | 3200 | 0.7424 | 8.86 | 0.9396 | -39.5 | 1.26 | -9.0 | -4.71 | 0.0 |
| office_10db | SYNTHETIC | radio-fx | 1600 | 0.6991 | 8.92 | 0.9087 | -30.02 | 1.08 | -9.0 | -4.05 | 0.0 |
| outdoor_5db | SYNTHETIC | reference | 3200 | 0.7099 | 8.53 | 0.7984 | -26.06 | -1.03 | -7.38 | -4.44 | 0.0 |
| outdoor_5db | SYNTHETIC | reference | 1600 | 0.6502 | 8.44 | 0.7851 | -24.52 | -0.56 | -7.38 | -3.88 | 0.0 |
| outdoor_5db | SYNTHETIC | radio-fx | 3200 | 0.7057 | 8.69 | 0.7916 | -65.77 | -0.81 | -7.38 | -6.11 | 0.0 |
| outdoor_5db | SYNTHETIC | radio-fx | 1600 | 0.6463 | 8.55 | 0.7869 | -35.16 | -0.17 | -7.38 | -4.65 | 0.0 |
| silence | SYNTHETIC | reference | 3200 | None | None | None | None | None | -240.0 | -56.68 | 0.0 |
| silence | SYNTHETIC | reference | 1600 | None | None | None | None | None | -240.0 | -49.4 | 0.0 |
| silence | SYNTHETIC | radio-fx | 3200 | None | None | None | None | None | -240.0 | -62.01 | 0.0 |
| silence | SYNTHETIC | radio-fx | 1600 | None | None | None | None | None | -240.0 | -42.32 | 0.0 |
| noise_floor | SYNTHETIC | reference | 3200 | 0.261 | 8.36 | -0.2345 | -41.77 | -5.29 | -47.52 | -49.89 | 0.0 |
| noise_floor | SYNTHETIC | reference | 1600 | 0.1427 | 7.91 | 0.0945 | -47.19 | -3.98 | -47.52 | -49.17 | 0.0 |
| noise_floor | SYNTHETIC | radio-fx | 3200 | 0.2489 | 8.36 | -0.3385 | -56.29 | -5.53 | -47.52 | -49.72 | 0.0 |
| noise_floor | SYNTHETIC | radio-fx | 1600 | 0.1282 | 7.89 | 0.0787 | -57.2 | -3.52 | -47.52 | -41.43 | 0.0 |
| short | SYNTHETIC | reference | 3200 | 0.8929 | 7.51 | 0.9634 | -14.41 | 0.97 | -10.47 | -6.72 | 0.0 |
| short | SYNTHETIC | reference | 1600 | 0.8688 | 7.76 | 0.9165 | -12.62 | 1.02 | -10.47 | -5.08 | 0.0 |
| short | SYNTHETIC | radio-fx | 3200 | 0.8924 | 7.75 | 0.9549 | -17.8 | 1.39 | -10.47 | -6.21 | 0.0 |
| short | SYNTHETIC | radio-fx | 1600 | 0.8668 | 8.03 | 0.9185 | -28.84 | 1.43 | -10.47 | -4.6 | 0.0 |
| long | SYNTHETIC | reference | 3200 | 0.8837 | 7.44 | 0.9776 | -28.31 | 0.82 | -9.26 | -5.88 | 0.0 |
| long | SYNTHETIC | reference | 1600 | 0.864 | 7.56 | 0.9502 | -27.01 | 0.14 | -9.26 | -4.21 | 0.0 |
| long | SYNTHETIC | radio-fx | 3200 | 0.8837 | 7.55 | 0.9772 | -20.72 | 1.24 | -9.26 | -5.55 | 0.0 |
| long | SYNTHETIC | radio-fx | 1600 | 0.8653 | 7.63 | 0.9497 | -23.99 | 0.55 | -9.26 | -3.74 | 0.0 |
| sweep | SYNTHETIC | reference | 3200 | 0.2604 | 26.94 | 0.0338 | -33.8 | -15.89 | -12.04 | -15.79 | 0.0 |
| sweep | SYNTHETIC | reference | 1600 | 0.1852 | 27.77 | -0.0016 | -42.58 | -22.65 | -12.04 | -18.56 | 0.0 |
| sweep | SYNTHETIC | radio-fx | 3200 | 0.4051 | 17.57 | -0.0614 | -30.73 | -14.04 | -12.04 | -15.93 | 0.0 |
| sweep | SYNTHETIC | radio-fx | 1600 | 0.344 | 20.1 | -0.0086 | -46.06 | -28.84 | -12.04 | -20.13 | 0.0 |
| codec2:hts1a | LOCAL-REFERENCE-SAMPLE | reference | 3200 | 0.9252 | 8.07 | 0.9816 | -37.42 | 0.19 | -3.73 | -2.39 | 0.0 |
| codec2:hts1a | LOCAL-REFERENCE-SAMPLE | reference | 1600 | 0.8991 | 8.5 | 0.9678 | -45.33 | -0.2 | -3.73 | -2.38 | 0.0 |
| codec2:hts1a | LOCAL-REFERENCE-SAMPLE | radio-fx | 3200 | 0.9301 | 8.12 | 0.9841 | -25.51 | 0.7 | -3.73 | -2.8 | 0.0 |
| codec2:hts1a | LOCAL-REFERENCE-SAMPLE | radio-fx | 1600 | 0.9088 | 8.6 | 0.9728 | -25.84 | 0.39 | -3.73 | -2.7 | 0.0 |
| codec2:hts2a | LOCAL-REFERENCE-SAMPLE | reference | 3200 | 0.8801 | 9.16 | 0.9688 | -13.25 | 0.72 | -4.76 | -5.43 | 0.0 |
| codec2:hts2a | LOCAL-REFERENCE-SAMPLE | reference | 1600 | 0.8511 | 9.45 | 0.9546 | -14.02 | 0.51 | -4.76 | -4.61 | 0.0 |
| codec2:hts2a | LOCAL-REFERENCE-SAMPLE | radio-fx | 3200 | 0.8772 | 9.41 | 0.9705 | -19.85 | 1.14 | -4.76 | -5.3 | 0.0 |
| codec2:hts2a | LOCAL-REFERENCE-SAMPLE | radio-fx | 1600 | 0.8456 | 9.7 | 0.9566 | -18.03 | 1.15 | -4.76 | -3.44 | 0.0 |
| codec2:kristoff | LOCAL-REFERENCE-SAMPLE | reference | 3200 | 0.7915 | 8.77 | 0.9207 | -35.11 | -0.81 | -2.16 | -1.0 | 0.0 |
| codec2:kristoff | LOCAL-REFERENCE-SAMPLE | reference | 1600 | 0.7565 | 8.78 | 0.8796 | -35.84 | -0.91 | -2.16 | -0.81 | 0.0 |
| codec2:kristoff | LOCAL-REFERENCE-SAMPLE | radio-fx | 3200 | 0.815 | 8.93 | 0.924 | -28.48 | -0.5 | -2.16 | -0.0 | 0.005 |
| codec2:kristoff | LOCAL-REFERENCE-SAMPLE | radio-fx | 1600 | 0.7791 | 8.97 | 0.8846 | -34.99 | -0.45 | -2.16 | -0.19 | 0.0 |
| codec2:ve9qrp_10s | LOCAL-REFERENCE-SAMPLE | reference | 3200 | 0.8574 | 7.77 | 0.8894 | -34.23 | -0.55 | -0.0 | -1.17 | 0.0 |
| codec2:ve9qrp_10s | LOCAL-REFERENCE-SAMPLE | reference | 1600 | 0.8117 | 8.07 | 0.8751 | -32.27 | -0.83 | -0.0 | -0.83 | 0.0 |
| codec2:ve9qrp_10s | LOCAL-REFERENCE-SAMPLE | radio-fx | 3200 | 0.8554 | 7.89 | 0.8856 | -32.32 | -0.11 | -0.0 | -1.2 | 0.0 |
| codec2:ve9qrp_10s | LOCAL-REFERENCE-SAMPLE | radio-fx | 1600 | 0.8129 | 8.23 | 0.8681 | -29.28 | -0.44 | -0.0 | -0.49 | 0.0 |

## Mean over speech items (demo_male, female, slow, fast, short, long, low/high volume)

| backend | mode | mean STOI | mean LSD dB | mean env r |
|---|---|---|---|---|
| reference | 3200 | 0.871 | 8.1737 | 0.9624 |
| reference | 1600 | 0.8501 | 8.3175 | 0.9331 |
| radio-fx | 3200 | 0.8646 | 8.205 | 0.9576 |
| radio-fx | 1600 | 0.8436 | 8.3413 | 0.9278 |
