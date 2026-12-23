<!-- SPDX-License-Identifier: MIT -->
# Codec comparison

HOST measurement; the DM32 microphone chain and all channels are SIMULATED. Scripts: `bench/codec_eval.py`, `bench/voice_channel.py`. Listening page: `listening/index.html`.
**No person has rated these codecs yet.** Scores by machines are indications.

## Was the FP2.1 comparison of IMBE sound?

It was honest about its limits, but too small to decide.

| Weakness | Effect | Here |
|---|---|---|
| 8 clips per language | Hebrew gain −5.6 points, interval −11.9 to +0.6: undecided | 32 per language |
| All 8 Hebrew speakers male | says nothing about female voices | 16 female + 16 male (from the training split) |
| Clean speech only for IMBE | noise untested | 10 dB babble |
| No bit errors | sensitivity unknown | per-bit test, uniform errors, full channel |
| "No late entry" | wrong conclusion about framing | solved in [HD_LIVE_PROTOCOL](HD_LIVE_PROTOCOL.md) |
| One STOI number for vocoders | STOI punishes codecs that do not keep the waveform | still true here |

**Statistical power.** Between clips the Hebrew CER difference scatters by about 29 points here. With 8 clips only a mean difference of about 29 points would be found
reliably (80 % power); with 32 clips about 14. FP2.1's "undecided" was therefore a matter of sample size, and any difference below 14 points is still uncertain in this study.

New limits: FLEURS gives no speaker names, so clips of one gender may share speakers; the recogniser may have seen FLEURS in training; Hebrew recognition is weak even on
clean speech.

## Quality without channel errors

32 clips per language. CER = character errors of Whisper large-v3-turbo, percent, lower is better. "–" = not run.

| condition | STOI he | STOI en | ESTOI he | ESTOI en | CER he | CER en |
|---|---:|---:|---:|---:|---:|---:|
| source | - | - | - | - | - | - |
| tx_no_codec | 0.906 | 0.869 | 0.825 | 0.753 | - | - |
| noisy:tx_no_codec | 0.765 | 0.741 | 0.628 | 0.582 | - | - |
| codec2_3200_fx | 0.686 | 0.712 | 0.505 | 0.568 | 43.4 | 7.8 |
| noisy:codec2_3200_fx | 0.605 | 0.634 | 0.420 | 0.472 | 63.0 | 23.8 |
| codec2_3200_float | 0.696 | 0.717 | 0.522 | 0.573 | - | - |
| mbe_2400 | 0.744 | 0.718 | 0.600 | 0.570 | - | - |
| imbe_4400 | 0.762 | 0.728 | 0.643 | 0.614 | 22.5 | 5.2 |
| noisy:imbe_4400 | 0.669 | 0.648 | 0.532 | 0.518 | 50.8 | 10.8 |
| amr_4750 | 0.771 | 0.760 | 0.624 | 0.619 | 33.6 | 6.4 |
| noisy:amr_4750 | 0.667 | 0.663 | 0.506 | 0.502 | - | - |
| amr_5900 | 0.797 | 0.783 | 0.656 | 0.641 | - | - |
| amr_7950 | 0.802 | 0.783 | 0.674 | 0.658 | - | - |
| speex_5950 | 0.765 | 0.757 | 0.610 | 0.601 | - | - |
| speex_8000 | 0.799 | 0.785 | 0.663 | 0.638 | - | - |
| opus_6000_60ms | 0.675 | 0.672 | 0.551 | 0.546 | - | - |
| opus_6000 | 0.711 | 0.706 | 0.572 | 0.562 | - | - |
| opus_8000 | 0.793 | 0.781 | 0.652 | 0.625 | - | - |
| opus_12000 | 0.840 | 0.825 | 0.718 | 0.682 | - | - |
| opus_16000 | 0.859 | 0.838 | 0.747 | 0.702 | - | - |
| opus_24000 | 0.873 | 0.849 | 0.770 | 0.719 | - | - |

### Difference to today's codec (Codec2 3200, fixed point), 95 % interval

| condition | dSTOI he | dSTOI en | dCER he | dCER en |
|---|---:|---:|---:|---:|
| tx_no_codec | +0.220 [+0.195, +0.245] | +0.158 [+0.142, +0.175] | - | - |
| noisy:tx_no_codec | +0.160 [+0.143, +0.177] | +0.107 [+0.095, +0.120] | - | - |
| codec2_3200_float | +0.010 [+0.007, +0.014] | +0.005 [+0.002, +0.009] | - | - |
| mbe_2400 | +0.058 [+0.039, +0.077] | +0.006 [+0.001, +0.011] | - | - |
| imbe_4400 | +0.077 [+0.056, +0.097] | +0.016 [+0.009, +0.024] | -20.9 [-31.0, -11.5] | -2.6 [-5.2, -0.2] |
| noisy:imbe_4400 | +0.063 [+0.046, +0.081] | +0.014 [+0.005, +0.023] | -12.2 [-24.8, +0.5] | -13.0 [-24.6, -3.7] |
| amr_4750 | +0.086 [+0.066, +0.105] | +0.048 [+0.037, +0.060] | -9.8 [-18.2, -2.1] | -1.4 [-5.8, +1.5] |
| noisy:amr_4750 | +0.062 [+0.046, +0.077] | +0.029 [+0.019, +0.039] | - | - |
| amr_5900 | +0.112 [+0.093, +0.130] | +0.071 [+0.059, +0.084] | - | - |
| amr_7950 | +0.116 [+0.098, +0.133] | +0.071 [+0.057, +0.086] | - | - |
| speex_5950 | +0.079 [+0.063, +0.095] | +0.045 [+0.036, +0.055] | - | - |
| speex_8000 | +0.114 [+0.096, +0.131] | +0.073 [+0.063, +0.084] | - | - |
| opus_6000_60ms | -0.011 [-0.029, +0.006] | -0.040 [-0.052, -0.028] | - | - |
| opus_6000 | +0.025 [+0.010, +0.041] | -0.006 [-0.018, +0.007] | - | - |
| opus_8000 | +0.108 [+0.091, +0.124] | +0.069 [+0.058, +0.081] | - | - |
| opus_12000 | +0.154 [+0.135, +0.173] | +0.113 [+0.101, +0.126] | - | - |
| opus_16000 | +0.174 [+0.152, +0.194] | +0.126 [+0.114, +0.140] | - | - |
| opus_24000 | +0.187 [+0.164, +0.209] | +0.137 [+0.124, +0.152] | - | - |

### Reading it

- **IMBE is recognised better than Codec2 in Hebrew**: 23 of 32 clips better, 8 worse. The mean gain of 21 points exaggerates: on some clips the recogniser breaks down completely with Codec2.
  The **median gain is 8 points**, and 9 points remain without the clips where any codec caused a breakdown (CER 60 % or more). Female and male voices gain alike (−20 and −22).
- In English the typical clip does not change (median 0); the mean gains 3 points.
- **In 10 dB babble** (16 clips per language) IMBE keeps its lead: Hebrew median −7, 11 better and 5 worse, but the interval of the mean still touches zero; English 14 better, 1 worse.
- AMR 4.75 has the better STOI, yet IMBE has the lower Hebrew CER. The two measures disagree, so only listeners can rank these two.
- Codec2's decoder uses random phases: the same Hebrew clips scored 44.7 and 43.4 % in two runs, with single clips moving by about 10 points. That noise is part of every comparison here.
- A recogniser is not a listener. Nothing here says how pleasant a codec sounds.

**Metallic or robotic sound** cannot be read from these numbers. IMBE and MBE model voicing in several bands, Codec2 3200 with one voicing decision per 10 ms, which is the usual explanation for its buzz.
That is theory; the blind page is the test.

## Bit errors

STOI with random errors and no protection, 16 clips:

| Bit errors | 0 | 0.1 % | 0.3 % | 1 % | 2 % | 5 % |
|---|---:|---:|---:|---:|---:|---:|
| Codec2 3200 | 0.68 | 0.67 | 0.64 | 0.57 | 0.50 | 0.36 |
| IMBE 4400 | 0.74 | 0.71 | 0.67 | 0.57 | 0.47 | 0.32 |
| AMR 4.75 | 0.76 | 0.74 | 0.71 | 0.62 | 0.54 | 0.40 |

- AMR 4.75 is best throughout. IMBE beats Codec2 below about 1 % errors and falls behind it above that: it packs more meaning into each bit. **It needs its protection.**
- Per-bit test (`results/voice_channel.json`): in IMBE bits 0 to 7 (pitch and first gain bits) do 2.7 to 6.9 dB of damage and most bits after 25 under 1 dB, except 48, 85 and 86. AMR is flatter: 1.0 to 2.9 dB.
  Codec2's values are hidden by its decoder's random phases and are not usable.

Over the complete channel: see [HD_LIVE_PROTOCOL](HD_LIVE_PROTOCOL.md).

## Delay added by codec and framing

| | Codec look-ahead and frame | Frame on air | Before decoding is possible |
|---|---|---|---|
| Codec2 3200 in M17 | 20 ms | 40 ms | 40 ms frame |
| IMBE / MBE in HD LIVE | 20 ms frame, plus the encoder's look-ahead (not measured) | 40 ms | the same |
| AMR-NB | 20 ms + 5 ms | 40 ms | the same |
| Opus | 20 ms + 6.5 ms | – | store and forward |

HD LIVE adds one more 40 ms header at the start of a call and nothing during it.

## Size and speed
[RESOURCE_BUDGET](RESOURCE_BUDGET.md). In short: IMBE and MBE are smaller and faster than Codec2; AMR, Speex and Opus do not fit the audio task's stack.

## Licences
Findings, not legal advice.

| Codec | Code used here | Rights in the method |
|---|---|---|
| Codec2, c2fx | LGPL 2.1; the c2fx tables' licence is still open in this project (IR-22A-6) | designed to be free |
| IMBE 4400 | RadioFoundry's, MIT, with ISC tables | patents [reported expired](https://en.wikipedia.org/wiki/Multi-Band_Excitation); secondary source. **Needs a legal check** |
| MBE 2400 | RadioFoundry's own format | not AMBE+2, but close enough to need the same check: AMBE+2 is [reported protected until 2028](https://docs.rs/crate/blip25-mbe/0.1.0) |
| AMR-NB | opencore-amr, Apache 2.0; its notice says it grants no patent rights | 1999 standard; [pool existed](https://en.wikipedia.org/wiki/Adaptive_Multi-Rate_audio_codec); expiry not confirmed |
| Speex, Opus | BSD | designed royalty-free |
| MELPe | – | restricted licences; not run |
| TETRA ACELP | – | ETSI copyright on the code; not run |

No third-party codec source or library is in this repository. The listening page holds only decoded audio from FLEURS clips (CC BY 4.0, `listening/ATTRIBUTION.md`).
