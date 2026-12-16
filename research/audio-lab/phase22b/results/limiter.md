# Phase 22B.4 limiter comparison (HOST, SYNTHETIC raw mic; gain steps 5 and 10)

Backends: radio-fx, reference. Raw mic: speech at {'quiet': -68.0, 'normal': -58.0, 'loud': -48.0, 'shout': -42.0} dBFS active RMS + DC 2750 + -84 dBFS floor. STOI against the clean synthetic speech.

| chain | STOI radio-fx 3200 mean / min | STOI radio-fx 1600 mean / min | runs with decoder-output clipping (radio-fx 3200 / 1600) | max output clip % | max codec-input clip % | quiet STOI |
|---|---|---|---|---|---|---|
| none | 0.687 / 0.481 | 0.6861 / 0.5021 | 0 / 0 of 16 | 0.0 | 0.0 | 0.4907 |
| existing | 0.8473 / 0.7291 | 0.8311 / 0.722 | 6 / 3 of 16 | 0.4817 | 0.0 | 0.8476 |
| hpf_only | 0.8174 / 0.572 | 0.8074 / 0.6027 | 5 / 3 of 16 | 0.4323 | 18.06 | 0.8472 |
| hard_clip | 0.2863 / 0.2671 | 0.3338 / 0.3196 | 0 / 16 of 16 | 0.049 | 100.0 | 0.2863 |
| miclimit_24k | 0.8583 / 0.7801 | 0.84 / 0.7624 | 6 / 3 of 16 | 0.3187 | 0.0 | 0.8476 |
| miclimit_20k | 0.8703 / 0.7952 | 0.853 / 0.7785 | 6 / 3 of 16 | 0.1422 | 0.0 | 0.8476 |
| miclimit_16k | 0.8793 / 0.7952 | 0.8625 / 0.7785 | 0 / 3 of 16 | 0.0049 | 0.0 | 0.8476 |
| existing_soft | 0.8473 / 0.7332 | 0.8312 / 0.7238 | 6 / 5 of 16 | 0.4828 | 0.0 | 0.8476 |
| hpf_soft | 0.8126 / 0.5525 | 0.803 / 0.5804 | 4 / 4 of 16 | 0.4471 | 0.0 | 0.8472 |
| hpf_lookahead | 0.8351 / 0.6726 | 0.8187 / 0.6755 | 6 / 4 of 16 | 0.5188 | 0.0 | 0.8441 |

## Cost

| chain | latency ms | Python ms / audio s | est. ops / sample | est. state B |
|---|---|---|---|---|
| none | 0.0 | 0.01 | 0 | 0 |
| existing | 0.0 | 5.88 | 14 | 16 |
| hpf_only | 0.0 | 2.46 | 8 | 8 |
| hard_clip | 0.0 | 0.03 | 3 | 0 |
| miclimit_24k | 0.0 | 5.97 | 14 | 16 |
| miclimit_20k | 0.0 | 5.96 | 14 | 16 |
| miclimit_16k | 0.0 | 5.92 | 14 | 16 |
| existing_soft | 0.0 | 6.38 | 20 | 16 |
| hpf_soft | 0.0 | 2.54 | 14 | 8 |
| hpf_lookahead | 2.0 | 4.54 | 30 | 80 |

RadioFoundry's own C chain on this host: 5.28 ns per sample (HOST-x86).

## Silence (DC offset + floor only)

| step | chain | codec input RMS | input DC | radio-fx 3200 out RMS | radio-fx 1600 out RMS | reference 3200 out RMS | reference 1600 out RMS |
|---|---|---|---|---|---|---|---|
| step5_default | none | -21.52 | 2750.0 | -49.34 | -40.57 | -49.59 | -47.72 |
| step5_default | existing | -51.04 | 12.8 | -51.9 | -51.14 | -52.27 | -51.95 |
| step5_default | hpf_only | -51.01 | 12.4 | -51.83 | -51.07 | -52.23 | -51.88 |
| step5_default | hard_clip | -0.0 | 32767.0 | -32.92 | -28.76 | -31.07 | -26.43 |
| step5_default | miclimit_24k | -51.04 | 12.8 | -51.9 | -51.14 | -52.21 | -51.94 |
| step5_default | miclimit_20k | -51.04 | 12.8 | -51.9 | -51.14 | -52.25 | -51.94 |
| step5_default | miclimit_16k | -51.04 | 12.8 | -51.9 | -51.14 | -52.27 | -51.96 |
| step5_default | existing_soft | -51.04 | 12.8 | -51.9 | -51.14 | -52.27 | -51.95 |
| step5_default | hpf_soft | -51.01 | 12.4 | -51.83 | -51.07 | -52.22 | -51.89 |
| step5_default | hpf_lookahead | -51.02 | 12.4 | -51.85 | -51.13 | -52.24 | -51.88 |
| step10_max | none | -21.52 | 2750.0 | -49.34 | -40.57 | -49.63 | -47.72 |
| step10_max | existing | -41.02 | 40.5 | -41.83 | -41.42 | -42.2 | -41.86 |
| step10_max | hpf_only | -41.01 | 40.1 | -41.87 | -41.44 | -42.21 | -41.91 |
| step10_max | hard_clip | -0.0 | 32767.0 | -32.92 | -28.76 | -31.07 | -26.43 |
| step10_max | miclimit_24k | -41.02 | 40.5 | -41.83 | -41.42 | -42.16 | -41.88 |
| step10_max | miclimit_20k | -41.02 | 40.5 | -41.83 | -41.42 | -42.22 | -41.88 |
| step10_max | miclimit_16k | -41.02 | 40.5 | -41.83 | -41.42 | -42.19 | -41.89 |
| step10_max | existing_soft | -41.02 | 40.5 | -41.83 | -41.42 | -42.22 | -41.89 |
| step10_max | hpf_soft | -41.01 | 40.1 | -41.87 | -41.44 | -42.2 | -41.89 |
| step10_max | hpf_lookahead | -41.01 | 40.1 | -41.86 | -41.45 | -42.26 | -41.9 |
