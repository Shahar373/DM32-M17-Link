# Phase 22C: limiter ceiling study (28000 production vs 24000, 20000, 16000, 12000)

**Label: HOST (x86-64) / SYNTHETIC inputs; radio fixed-point codecs (radio-fx); bit-exact port of hpf1 + miclimit.** No radio, microphone or network. The production limiter (ceiling 28000) is NOT changed; other ceilings exist only in this lab run. Raw numbers: `limiter_results.json`.

Commands:

```sh
research/audio-lab/phase22c/build_native_lab.sh
AUDIOLAB_NATIVE=$PWD/research/audio-lab/phase22c/build/native/libaudiolab_native.so \
    python3 research/audio-lab/phase22c/limiter_study.py
```

Runtime 73.8 s, no subsampling. Inputs: the lab's two synthetic voices (`corpus.synth_speech`, male f0 115 Hz, female f0 210 Hz, 5 s) on the Phase 22B synthetic raw mic (DC 2750, -84 dBFS floor) at raw active-RMS levels quiet -68, normal -58, loud -48, shout -42, shout_clipped -6 dBFS (`shout_clipped`: the synthetic raw mic itself saturates at int16 before the chain, see section 5); office-like noise only at -60 and -50 dBFS raw RMS; silence (DC + floor). Gain = DM-32UV mic chain, step 5 = +33.0 dB, step 10 = +43.0 dB. Codecs: c2fx 1.0.0 (3200) and c2x1600 (1600) as compiled for the radio. STOI against the clean voice: `stoi_lab` is the lab's implementation (the one Phase 22B used), `pystoi` the pystoi package (classic STOI).

## Measured

### 1. Reproduction of Phase 22B / 25.1

limiter_spot.py configuration (normal, loud and shout = its 24 rows, steps 5 and 10, both voices, 28000 vs 16000, radio-fx, both codecs): **48 of 48** codec results identical to `research/audio-lab/phase22b/results/limiter.json` in STOI, output clip %, output peak and RMS.

Python port vs RadioFoundry's C hpf1 + miclimit (librfdsp_ref, ceiling 28000), sample for sample: normal_step5 identical, normal_step10 identical, shout_step5 identical, shout_step10 identical, shout_clipped_step5 identical, shout_clipped_step10 identical.

Examples (from the reproduction): male shout step 5 3200 existing: STOI 0.765, clip 0.4348 %; male shout step 5 3200 miclimit_16k: STOI 0.8619, clip 0.0 %; male shout step 10 1600 existing: STOI 0.7296, clip 0.4118 %; male shout step 10 1600 miclimit_16k: STOI 0.8532, clip 0.0049 %

### 2. Summary per ceiling (speech inputs; mean over 2 voices)

Step 5:

| level | ceiling | in peak dBFS | in RMS dBFS | in >=32000 % | limited blocks % | limiter SI-SDR dB | 3200 STOI lab / pystoi | 3200 out RMS (d vs 28000) | 3200 out clip % | 1600 STOI lab / pystoi | 1600 out RMS (d vs 28000) | 1600 out clip % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quiet | 28000 | -25.38 | -38.40 | 0.0000 | 0.0 | 59.44 | 0.8456 / 0.8476 | -36.46 (0.00) | 0.0000 | 0.8237 / 0.8280 | -36.72 (0.00) | 0.0000 |
| quiet | 24000 | -25.38 | -38.40 | 0.0000 | 0.0 | 59.44 | 0.8456 / 0.8476 | -36.46 (0.00) | 0.0000 | 0.8237 / 0.8280 | -36.72 (0.00) | 0.0000 |
| quiet | 20000 | -25.38 | -38.40 | 0.0000 | 0.0 | 59.44 | 0.8456 / 0.8476 | -36.46 (0.00) | 0.0000 | 0.8237 / 0.8280 | -36.72 (0.00) | 0.0000 |
| quiet | 16000 | -25.38 | -38.40 | 0.0000 | 0.0 | 59.44 | 0.8456 / 0.8476 | -36.46 (0.00) | 0.0000 | 0.8237 / 0.8280 | -36.72 (0.00) | 0.0000 |
| quiet | 12000 | -25.38 | -38.40 | 0.0000 | 0.0 | 59.44 | 0.8456 / 0.8476 | -36.46 (0.00) | 0.0000 | 0.8237 / 0.8280 | -36.72 (0.00) | 0.0000 |
| normal | 28000 | -15.88 | -28.59 | 0.0000 | 0.0 | 68.64 | 0.9096 / 0.9109 | -26.50 (0.00) | 0.0000 | 0.8888 / 0.8920 | -27.11 (0.00) | 0.0000 |
| normal | 24000 | -15.88 | -28.59 | 0.0000 | 0.0 | 68.64 | 0.9096 / 0.9109 | -26.50 (0.00) | 0.0000 | 0.8888 / 0.8920 | -27.11 (0.00) | 0.0000 |
| normal | 20000 | -15.88 | -28.59 | 0.0000 | 0.0 | 68.64 | 0.9096 / 0.9109 | -26.50 (0.00) | 0.0000 | 0.8888 / 0.8920 | -27.11 (0.00) | 0.0000 |
| normal | 16000 | -15.88 | -28.59 | 0.0000 | 0.0 | 68.64 | 0.9096 / 0.9109 | -26.50 (0.00) | 0.0000 | 0.8888 / 0.8920 | -27.11 (0.00) | 0.0000 |
| normal | 12000 | -15.88 | -28.59 | 0.0000 | 0.0 | 68.64 | 0.9096 / 0.9109 | -26.50 (0.00) | 0.0000 | 0.8888 / 0.8920 | -27.11 (0.00) | 0.0000 |
| loud | 28000 | -5.92 | -18.61 | 0.0000 | 0.0 | 78.44 | 0.9058 / 0.9068 | -17.00 (0.00) | 0.0000 | 0.8912 / 0.8926 | -17.64 (0.00) | 0.0000 |
| loud | 24000 | -5.92 | -18.61 | 0.0000 | 0.0 | 78.44 | 0.9058 / 0.9068 | -17.00 (0.00) | 0.0000 | 0.8912 / 0.8926 | -17.64 (0.00) | 0.0000 |
| loud | 20000 | -5.92 | -18.61 | 0.0000 | 0.0 | 78.44 | 0.9058 / 0.9068 | -17.00 (0.00) | 0.0000 | 0.8912 / 0.8926 | -17.64 (0.00) | 0.0000 |
| loud | 16000 | -6.28 | -18.62 | 0.0000 | 1.6 | 57.89 | 0.9058 / 0.9068 | -17.02 (-0.03) | 0.0000 | 0.8912 / 0.8925 | -17.66 (-0.01) | 0.0000 |
| loud | 12000 | -8.73 | -19.59 | 0.0000 | 43.0 | 20.64 | 0.9036 / 0.9044 | -17.92 (-0.93) | 0.0000 | 0.8872 / 0.8886 | -18.52 (-0.88) | 0.0000 |
| shout | 28000 | -1.37 | -12.81 | 0.0000 | 17.6 | 28.23 | 0.8086 / 0.8101 | -14.45 (0.00) | 0.2483 | 0.7990 / 0.8009 | -15.04 (0.00) | 0.1850 |
| shout | 24000 | -2.71 | -13.56 | 0.0000 | 42.4 | 20.73 | 0.8281 / 0.8294 | -14.62 (-0.17) | 0.1865 | 0.8134 / 0.8154 | -15.21 (-0.17) | 0.1483 |
| shout | 20000 | -4.29 | -14.94 | 0.0000 | 67.8 | 18.12 | 0.8564 / 0.8571 | -15.03 (-0.58) | 0.0580 | 0.8439 / 0.8453 | -15.63 (-0.59) | 0.0563 |
| shout | 16000 | -6.23 | -16.86 | 0.0000 | 83.6 | 17.77 | 0.8785 / 0.8795 | -16.05 (-1.60) | 0.0000 | 0.8674 / 0.8688 | -16.66 (-1.61) | 0.0024 |
| shout | 12000 | -8.73 | -19.34 | 0.0000 | 93.2 | 17.48 | 0.8932 / 0.8945 | -17.75 (-3.30) | 0.0000 | 0.8785 / 0.8800 | -18.34 (-3.29) | 0.0000 |
| shout_clipped | 28000 | -1.37 | -11.12 | 0.0000 | 100.0 | 23.24 | 0.7595 / 0.7599 | -14.53 (0.00) | 0.2396 | 0.7584 / 0.7602 | -14.84 (0.00) | 0.2206 |
| shout_clipped | 24000 | -2.71 | -12.46 | 0.0000 | 100.0 | 23.32 | 0.7920 / 0.7917 | -14.77 (-0.24) | 0.1964 | 0.7903 / 0.7919 | -15.08 (-0.24) | 0.1862 |
| shout_clipped | 20000 | -4.29 | -14.04 | 0.0000 | 100.0 | 23.39 | 0.8286 / 0.8276 | -15.10 (-0.57) | 0.1236 | 0.8224 / 0.8238 | -15.41 (-0.57) | 0.0956 |
| shout_clipped | 16000 | -6.23 | -15.97 | 0.0000 | 100.0 | 23.50 | 0.8616 / 0.8610 | -15.76 (-1.24) | 0.0013 | 0.8545 / 0.8558 | -16.07 (-1.23) | 0.0037 |
| shout_clipped | 12000 | -8.73 | -18.52 | 0.0000 | 100.0 | 23.39 | 0.8851 / 0.8853 | -17.07 (-2.55) | 0.0000 | 0.8762 / 0.8769 | -17.39 (-2.55) | 0.0000 |

Step 10:

| level | ceiling | in peak dBFS | in RMS dBFS | in >=32000 % | limited blocks % | limiter SI-SDR dB | 3200 STOI lab / pystoi | 3200 out RMS (d vs 28000) | 3200 out clip % | 1600 STOI lab / pystoi | 1600 out RMS (d vs 28000) | 1600 out clip % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quiet | 28000 | -15.38 | -28.39 | 0.0000 | 0.0 | 70.74 | 0.8496 / 0.8501 | -26.43 (0.00) | 0.0000 | 0.8276 / 0.8313 | -26.71 (0.00) | 0.0000 |
| quiet | 24000 | -15.38 | -28.39 | 0.0000 | 0.0 | 70.74 | 0.8496 / 0.8501 | -26.43 (0.00) | 0.0000 | 0.8276 / 0.8313 | -26.71 (0.00) | 0.0000 |
| quiet | 20000 | -15.38 | -28.39 | 0.0000 | 0.0 | 70.74 | 0.8496 / 0.8501 | -26.43 (0.00) | 0.0000 | 0.8276 / 0.8313 | -26.71 (0.00) | 0.0000 |
| quiet | 16000 | -15.38 | -28.39 | 0.0000 | 0.0 | 70.74 | 0.8496 / 0.8501 | -26.43 (0.00) | 0.0000 | 0.8276 / 0.8313 | -26.71 (0.00) | 0.0000 |
| quiet | 12000 | -15.38 | -28.39 | 0.0000 | 0.0 | 70.74 | 0.8496 / 0.8501 | -26.43 (0.00) | 0.0000 | 0.8276 / 0.8313 | -26.71 (0.00) | 0.0000 |
| normal | 28000 | -5.88 | -18.59 | 0.0000 | 0.0 | 79.44 | 0.8949 / 0.8960 | -17.05 (0.00) | 0.0000 | 0.8761 / 0.8786 | -17.70 (0.00) | 0.0000 |
| normal | 24000 | -5.88 | -18.59 | 0.0000 | 0.0 | 79.44 | 0.8949 / 0.8960 | -17.05 (0.00) | 0.0000 | 0.8761 / 0.8786 | -17.70 (0.00) | 0.0000 |
| normal | 20000 | -5.88 | -18.59 | 0.0000 | 0.0 | 79.44 | 0.8949 / 0.8960 | -17.05 (0.00) | 0.0000 | 0.8761 / 0.8786 | -17.70 (0.00) | 0.0000 |
| normal | 16000 | -6.32 | -18.61 | 0.0000 | 1.6 | 57.48 | 0.8951 / 0.8961 | -17.05 (-0.01) | 0.0000 | 0.8771 / 0.8794 | -17.70 (0.00) | 0.0000 |
| normal | 12000 | -8.73 | -19.61 | 0.0000 | 44.8 | 20.50 | 0.8913 / 0.8926 | -17.98 (-0.93) | 0.0000 | 0.8705 / 0.8732 | -18.61 (-0.91) | 0.0000 |
| loud | 28000 | -1.37 | -12.00 | 0.0000 | 78.6 | 17.84 | 0.7848 / 0.7861 | -14.35 (0.00) | 0.2520 | 0.7694 / 0.7720 | -14.97 (0.00) | 0.2291 |
| loud | 24000 | -2.70 | -13.34 | 0.0000 | 85.6 | 17.66 | 0.8203 / 0.8213 | -14.63 (-0.28) | 0.1643 | 0.7989 / 0.8014 | -15.24 (-0.28) | 0.1409 |
| loud | 20000 | -4.29 | -14.91 | 0.0000 | 91.8 | 17.47 | 0.8524 / 0.8536 | -15.06 (-0.71) | 0.0506 | 0.8366 / 0.8381 | -15.68 (-0.71) | 0.0711 |
| loud | 16000 | -6.23 | -16.84 | 0.0000 | 96.4 | 17.29 | 0.8754 / 0.8767 | -16.11 (-1.76) | 0.0000 | 0.8613 / 0.8637 | -16.72 (-1.75) | 0.0024 |
| loud | 12000 | -8.73 | -19.34 | 0.0000 | 99.6 | 17.16 | 0.8926 / 0.8939 | -17.77 (-3.42) | 0.0000 | 0.8744 / 0.8767 | -18.36 (-3.39) | 0.0000 |
| shout | 28000 | -1.37 | -11.98 | 0.0000 | 97.8 | 17.28 | 0.7793 / 0.7810 | -14.28 (0.00) | 0.2730 | 0.7733 / 0.7754 | -14.87 (0.00) | 0.2059 |
| shout | 24000 | -2.71 | -13.31 | 0.0000 | 99.6 | 17.23 | 0.8123 / 0.8136 | -14.53 (-0.25) | 0.1890 | 0.8007 / 0.8025 | -15.13 (-0.26) | 0.1544 |
| shout | 20000 | -4.29 | -14.89 | 0.0000 | 99.8 | 17.16 | 0.8478 / 0.8488 | -14.99 (-0.72) | 0.0667 | 0.8359 / 0.8373 | -15.62 (-0.74) | 0.0638 |
| shout | 16000 | -6.23 | -16.83 | 0.0000 | 99.8 | 17.01 | 0.8751 / 0.8760 | -16.04 (-1.76) | 0.0000 | 0.8627 / 0.8640 | -16.65 (-1.78) | 0.0024 |
| shout | 12000 | -8.73 | -19.33 | 0.0000 | 100.0 | 17.00 | 0.8897 / 0.8908 | -17.73 (-3.46) | 0.0000 | 0.8754 / 0.8769 | -18.33 (-3.46) | 0.0000 |
| shout_clipped | 28000 | -1.37 | -11.12 | 0.0000 | 100.0 | 23.24 | 0.7595 / 0.7599 | -14.53 (0.00) | 0.2396 | 0.7584 / 0.7602 | -14.84 (0.00) | 0.2206 |
| shout_clipped | 24000 | -2.71 | -12.46 | 0.0000 | 100.0 | 23.32 | 0.7920 / 0.7917 | -14.77 (-0.24) | 0.1964 | 0.7903 / 0.7919 | -15.08 (-0.24) | 0.1862 |
| shout_clipped | 20000 | -4.29 | -14.04 | 0.0000 | 100.0 | 23.39 | 0.8286 / 0.8276 | -15.10 (-0.57) | 0.1236 | 0.8224 / 0.8238 | -15.41 (-0.57) | 0.0956 |
| shout_clipped | 16000 | -6.23 | -15.97 | 0.0000 | 100.0 | 23.50 | 0.8616 / 0.8610 | -15.76 (-1.24) | 0.0013 | 0.8545 / 0.8558 | -16.07 (-1.23) | 0.0037 |
| shout_clipped | 12000 | -8.73 | -18.52 | 0.0000 | 100.0 | 23.39 | 0.8851 / 0.8853 | -17.07 (-2.55) | 0.0000 | 0.8762 / 0.8769 | -17.39 (-2.55) | 0.0000 |

### 3. No speech: background noise and silence

| input | step | ceiling | in RMS dBFS (d) | in peak dBFS | limited % | 3200 out RMS / peak dBFS | 1600 out RMS / peak dBFS |
|---|---|---|---|---|---|---|---|
| noise_-60 | 5 | 28000 | -28.29 (0.0) | -14.51 | 0.0 | -26.83 / -10.19 | -26.77 / -9.1 |
| noise_-60 | 5 | 24000 | -28.29 (0.0) | -14.51 | 0.0 | -26.83 / -10.19 | -26.77 / -9.1 |
| noise_-60 | 5 | 20000 | -28.29 (0.0) | -14.51 | 0.0 | -26.83 / -10.19 | -26.77 / -9.1 |
| noise_-60 | 5 | 16000 | -28.29 (0.0) | -14.51 | 0.0 | -26.83 / -10.19 | -26.77 / -9.1 |
| noise_-60 | 5 | 12000 | -28.29 (0.0) | -14.51 | 0.0 | -26.83 / -10.19 | -26.77 / -9.1 |
| noise_-60 | 10 | 28000 | -18.29 (0.0) | -4.51 | 0.0 | -17.38 / -0.0 | -17.34 / -0.0 |
| noise_-60 | 10 | 24000 | -18.29 (0.0) | -4.51 | 0.0 | -17.38 / -0.0 | -17.34 / -0.0 |
| noise_-60 | 10 | 20000 | -18.29 (0.0) | -4.51 | 0.0 | -17.38 / -0.0 | -17.34 / -0.0 |
| noise_-60 | 10 | 16000 | -18.38 (-0.09) | -6.23 | 7.6 | -17.45 / -1.9 | -17.39 / -1.68 |
| noise_-60 | 10 | 12000 | -19.33 (-1.04) | -8.73 | 58.4 | -18.17 / -3.18 | -18.08 / -3.56 |
| noise_-50 | 5 | 28000 | -18.3 (0.0) | -4.47 | 0.0 | -17.34 / -0.97 | -17.26 / -0.82 |
| noise_-50 | 5 | 24000 | -18.3 (0.0) | -4.47 | 0.0 | -17.34 / -0.97 | -17.26 / -0.82 |
| noise_-50 | 5 | 20000 | -18.3 (0.0) | -4.47 | 0.0 | -17.34 / -0.97 | -17.26 / -0.82 |
| noise_-50 | 5 | 16000 | -18.39 (-0.09) | -6.23 | 7.6 | -17.39 / -1.64 | -17.31 / -1.96 |
| noise_-50 | 5 | 12000 | -19.34 (-1.04) | -8.73 | 58.4 | -17.96 / -2.78 | -17.86 / -2.98 |
| noise_-50 | 10 | 28000 | -11.66 (0.0) | -1.37 | 97.6 | -15.76 / -0.0 | -15.68 / -0.0 |
| noise_-50 | 10 | 24000 | -12.99 (-1.33) | -2.7 | 99.6 | -15.77 / -0.0 | -15.71 / -0.0 |
| noise_-50 | 10 | 20000 | -14.57 (-2.91) | -4.29 | 99.6 | -15.84 / -0.0 | -15.78 / -0.0 |
| noise_-50 | 10 | 16000 | -16.51 (-4.85) | -6.23 | 100.0 | -16.26 / -0.45 | -16.19 / -0.47 |
| noise_-50 | 10 | 12000 | -19.01 (-7.35) | -8.73 | 100.0 | -17.77 / -3.02 | -17.66 / -1.98 |
| silence | 5 | 28000 | -51.02 (0.0) | -38.22 | 0.0 | -51.83 / -37.72 | -51.13 / -30.7 |
| silence | 5 | 24000 | -51.02 (0.0) | -38.22 | 0.0 | -51.83 / -37.72 | -51.13 / -30.7 |
| silence | 5 | 20000 | -51.02 (0.0) | -38.22 | 0.0 | -51.83 / -37.72 | -51.13 / -30.7 |
| silence | 5 | 16000 | -51.02 (0.0) | -38.22 | 0.0 | -51.83 / -37.72 | -51.13 / -30.7 |
| silence | 5 | 12000 | -51.02 (0.0) | -38.22 | 0.0 | -51.83 / -37.72 | -51.13 / -30.7 |
| silence | 10 | 28000 | -40.99 (0.0) | -28.22 | 0.0 | -41.79 / -27.58 | -41.35 / -23.75 |
| silence | 10 | 24000 | -40.99 (0.0) | -28.22 | 0.0 | -41.79 / -27.58 | -41.35 / -23.75 |
| silence | 10 | 20000 | -40.99 (0.0) | -28.22 | 0.0 | -41.79 / -27.58 | -41.35 / -23.75 |
| silence | 10 | 16000 | -40.99 (0.0) | -28.22 | 0.0 | -41.79 / -27.58 | -41.35 / -23.75 |
| silence | 10 | 12000 | -40.99 (0.0) | -28.22 | 0.0 | -41.79 / -27.58 | -41.35 / -23.75 |

### 4. Distortion indicator: 1 kHz sine through the chain only (no codec)

THD = harmonics 2-5 over the fundamental on 0.5-1.5 s; SI-SDR vs the same HPF + gain without limiter or saturation (the limiter's own error).

| raw RMS dBFS | step | 28000 THD / SI-SDR / peak | 24000 THD / SI-SDR / peak | 20000 THD / SI-SDR / peak | 16000 THD / SI-SDR / peak | 12000 THD / SI-SDR / peak |
|---|---|---|---|---|---|---|
| -45 | 5 | -51.97 / 87.21 / -9.07 | -51.97 / 87.21 / -9.07 | -51.97 / 87.21 / -9.07 | -51.97 / 87.21 / -9.07 | -51.97 / 87.21 / -9.07 |
| -45 | 10 | -51.97 / 95.76 / -1.37 | -51.94 / 91.24 / -2.71 | -51.91 / 89.64 / -4.29 | -51.89 / 89.13 / -6.23 | -51.93 / 87.69 / -8.73 |
| -40 | 5 | -60.51 / 93.68 / -4.11 | -60.51 / 93.68 / -4.11 | -60.54 / 91.45 / -4.29 | -60.53 / 93.08 / -6.23 | -60.38 / 88.34 / -8.73 |
| -40 | 10 | -60.49 / 96.62 / -1.37 | -60.56 / 92.76 / -2.71 | -60.54 / 91.45 / -4.29 | -60.53 / 93.08 / -6.23 | -60.38 / 88.34 / -8.73 |
| -35 | 5 | -66.20 / 98.98 / -1.37 | -66.08 / 93.84 / -2.71 | -66.20 / 89.58 / -4.29 | -65.99 / 86.85 / -6.23 | -65.92 / 89.62 / -8.73 |
| -35 | 10 | -66.20 / 98.98 / -1.37 | -66.08 / 93.84 / -2.71 | -66.20 / 89.58 / -4.29 | -65.99 / 86.85 / -6.23 | -65.92 / 89.62 / -8.73 |
| -30 | 5 | -85.68 / 94.20 / -1.37 | -86.69 / 97.49 / -2.71 | -88.19 / 93.77 / -4.29 | -86.75 / 106.10 / -6.23 | -85.52 / 88.67 / -8.73 |
| -30 | 10 | -85.68 / 94.20 / -1.37 | -86.69 / 97.49 / -2.71 | -88.19 / 93.77 / -4.29 | -86.75 / 106.10 / -6.23 | -85.52 / 88.67 / -8.73 |

### 5. Per voice (shout and shout_clipped, step 10)

| input | ceiling | in >=32000 n | raw clipped n | 3200 STOI lab | 3200 clip n | 1600 STOI lab | 1600 clip n |
|---|---|---|---|---|---|---|---|
| male_shout | 28000 | 0 | 0 | 0.7291 | 195 | 0.7296 | 168 |
| male_shout | 24000 | 0 | 0 | 0.7801 | 129 | 0.7696 | 126 |
| male_shout | 20000 | 0 | 0 | 0.8335 | 38 | 0.825 | 52 |
| male_shout | 16000 | 0 | 0 | 0.8606 | 0 | 0.8532 | 2 |
| male_shout | 12000 | 0 | 0 | 0.8719 | 0 | 0.8629 | 0 |
| male_shout_clipped | 28000 | 0 | 1026 | 0.7144 | 192 | 0.7233 | 179 |
| male_shout_clipped | 24000 | 0 | 1026 | 0.7549 | 158 | 0.7649 | 152 |
| male_shout_clipped | 20000 | 0 | 1026 | 0.8094 | 99 | 0.8117 | 78 |
| male_shout_clipped | 16000 | 0 | 1026 | 0.8469 | 1 | 0.8464 | 3 |
| male_shout_clipped | 12000 | 0 | 1026 | 0.8678 | 0 | 0.8647 | 0 |
| female_shout | 28000 | 0 | 0 | 0.8296 | 26 | 0.8171 | 0 |
| female_shout | 24000 | 0 | 0 | 0.8444 | 24 | 0.8318 | 0 |
| female_shout | 20000 | 0 | 0 | 0.8621 | 16 | 0.8468 | 0 |
| female_shout | 16000 | 0 | 0 | 0.8896 | 0 | 0.8722 | 0 |
| female_shout | 12000 | 0 | 0 | 0.9074 | 0 | 0.8879 | 0 |
| female_shout_clipped | 28000 | 0 | 1058 | 0.8046 | 2 | 0.7934 | 1 |
| female_shout_clipped | 24000 | 0 | 1058 | 0.8291 | 1 | 0.8158 | 0 |
| female_shout_clipped | 20000 | 0 | 1058 | 0.8477 | 1 | 0.8331 | 0 |
| female_shout_clipped | 16000 | 0 | 1058 | 0.8762 | 0 | 0.8625 | 0 |
| female_shout_clipped | 12000 | 0 | 1058 | 0.9025 | 0 | 0.8878 | 0 |

### 6. Observations (measured, HOST / SYNTHETIC)

- Quiet speech: identical at every ceiling and both steps (the limiter never engages). Normal speech: identical at
  step 5; at step 10 the 16000 ceiling limits 1.6 % of blocks (output -0.01 dB) and 12000 limits 45 % (-0.9 dB).
  Loud speech at step 5: identical down to 20000; 12000 limits 43 % of blocks (-0.9 dB, STOI -0.002 / -0.004).
- Shouted speech (shout at step 5, loud and shout at step 10, and the pre-clipped raw mic): every step down in ceiling
  raises STOI and lowers the decoded clipping monotonically. Shout, step 10, mean of both voices: 3200 STOI 0.779 /
  0.812 / 0.848 / 0.875 / 0.890 and decoded samples at full scale 0.273 / 0.189 / 0.067 / 0 / 0 % for 28000 / 24000
  / 20000 / 16000 / 12000; 1600 STOI 0.773 / 0.801 / 0.836 / 0.863 / 0.875, clipping 0.206 / 0.154 / 0.064 / 0.0024 /
  0 %. The output level cost of the same rows is 0 / -0.25 / -0.72 / -1.76 / -3.46 dB RMS.
- Before the encoder no sample reaches 32000 at any ceiling (the limiter caps at the ceiling, at most 28000 =
  -1.37 dBFS): **all full-scale samples are made by the codecs' decoders** overshooting an input that peaks at
  -1.4 dBFS. The male voice (f0 115 Hz) is hit much harder than the female voice (step 10 shout at 28000: 195 vs 26
  clipped samples at 3200; 168 vs 0 at 1600).
- The pre-clipped raw mic (`shout_clipped`, about 2.6 % of raw samples at int16) behaves like shout: lower ceilings
  remove the decoded clipping the same way; they cannot remove the raw clipping already in the input (its STOI stays
  0.02-0.05 below `shout` at 28000).
- Background noise only: at step 5 the -60 dBFS noise is never limited; -50 dBFS is limited only at 16000 (7.6 % of
  blocks) and 12000 (58 %). At step 10 -50 dBFS noise is limited almost all the time at every ceiling; lower ceilings
  cut the noise fed to the codec by 1.3 / 2.9 / 4.9 / 7.4 dB but the decoded noise by only 0.0-2.0 dB, and the decoded
  noise still reaches full scale at 28000 to 20000 (the codecs overshoot on loud noise too, even unlimited: -60 dBFS
  noise at step 10).
- Silence (DC + floor): identical at every ceiling. Its 1600 output peak of -30.7 dBFS is the start-up click of
  Task A (CLICK_RESULTS.md), not the limiter.
- Distortion indicator: on a steady 1 kHz tone the limiter adds no harmonic distortion at any ceiling (THD -52 to
  -88 dB, the same across ceilings at each level): miclimit is a per-block gain. Its cost is gain modulation, which
  SI-SDR against a linear chain shows on shouted speech (step 5 shout: 28.2 dB at 28000, 17.5-20.7 dB at 12000-24000).
  That cost is smaller, by STOI after the codec, than the codec overshoot clipping that a high ceiling allows.

Limits of this evidence: synthetic voices (crest factor about 10.5 dB, lower than real speech) through a model of the
radio chain; STOI does not penalise a lower level; no recording from the radio's microphone path exists (hardware
plan H-AUD-1); no listening test.

## Recommendations (separate from the measurements; nothing was changed)

- Keep the production ceiling at 28000 until H-AUD-1 (real microphone captures) and a listening test exist. This
  study changes no firmware, limiter or golden vector.
- If a change is pursued, the measured trade-off points to **16000** as the candidate (as Phase 22B proposed): it
  removes 98-100 % of the decoded full-scale samples on shouted speech at both rates (male shout step 10: 195 -> 0 at
  3200, 168 -> 2 at 1600), raises STOI by 0.04-0.13 per voice there (mean +0.09 to +0.10 for shout at step 10), is
  identical to 28000 for quiet and normal speech at the default step, and costs 0.7-2.2 dB of level on shouted
  speech (means 1.2-1.8 dB). **20000** is the conservative middle (about 70-75 % fewer clipped samples, -0.6 to -0.8 dB). **12000** gains
  little more STOI, costs about 3.5 dB on shouts and starts limiting normal speech at the top step and loud speech
  at the default step: not recommended.
- Confirm on hardware with low-pitched male voices first (they clip most), and check the decoded level against the
  receiver's AGC expectations before choosing between 16000 and 20000.

