# Performance: throughput, real time, endurance

**Labels:** every number on this page is SYNTHETIC IQ processed on **HOST x86_64**: a 4-CPU virtual Intel Xeon @ 2.30 GHz,
Python 3.13.18, numpy 2.5.3, commit `98bf8d4`. **None of it is a Raspberry Pi result.** The ARM64 CI job
(`ubuntu-24.04-arm`) is a GitHub runner, not a Pi either. Pi numbers come only from SDR-PL-10.

## 1. Throughput (`results/bench/throughput_HOST_x86_64.json`)

20 s of signal at each rate, in 50 ms blocks, processed as fast as possible on one core.

| Rate | Receiver | × real time | CPU share of one core at real time | Block p95 / p99 | Peak RSS |
|---|---|---|---|---|---|
| 250 kS/s | baseline | 43.7 | 2.3 % | 1.26 / 1.39 ms | 90 MB |
| 250 kS/s | modem | 33.2 | 3.0 % | 1.64 / 1.77 ms | 101 MB |
| 1 MS/s | baseline | 19.1 | 5.2 % | 2.92 / 3.04 ms | 246 MB |
| 1 MS/s | modem | 15.0 | 6.7 % | 3.54 / 3.66 ms | 269 MB |

The modem front end costs about 25–30 % more CPU than the baseline. At 1 MS/s it still uses under 7 % of one host core.

## 2. Real-time pacing (`results/bench/realtime_HOST_x86_64.json`)

Blocks arrive at the signal rate into a 40-block queue, as a live source would deliver them.

| Rate | Receiver | Max backlog | Dropped samples | Arrival → done p95 / p99 | CPU of one core |
|---|---|---|---|---|---|
| 250 kS/s | baseline | 1 block | 0 | 2.48 / 2.88 ms | 3.8 % |
| 250 kS/s | modem | 1 block | 0 | 3.28 / 4.10 ms | 5.0 % |
| 1 MS/s | baseline | 1 block | 0 | 5.04 / 6.84 ms | 7.6 % |
| 1 MS/s | modem | 1 block | 0 | 6.02 / 7.29 ms | 9.5 % |

## 3. Endurance, one hour of signal at 1 MS/s (`results/endurance/`)

The generator mixes several kinds of traffic:

- clean texts (Hebrew and English);
- texts with a short dropout;
- truncated and corrupted transmissions (damage placed inside the payload frames);
- voice streams;
- noise-only gaps;
- stream discontinuities.

The run fails on any false detection or any accepted damaged transmission.

| | Accelerated (seed 2026) | Real time (seed 17) |
|---|---|---|
| Signal / wall time | 3600.1 s / 390.5 s (9.0× real time) | REALTIME_PENDING |
| CPU share of real time | 10.8 % | REALTIME_PENDING |
| Clean texts decoded exactly | 1725 / 1725 | REALTIME_PENDING |
| Texts through a dropout | 177 / 177 | REALTIME_PENDING |
| Damaged transmissions accepted | 0 of 429 (221 truncated, 208 corrupted) | REALTIME_PENDING |
| False detections | 0 | REALTIME_PENDING |
| Voice streams, frames missing | 291 / 291, 0 missing (19 375 frames) | REALTIME_PENDING |
| RSS first / last / max | 281 / 177 / 338 MB | REALTIME_PENDING |
| Longest block | 9.9 ms | REALTIME_PENDING |
| Max lag behind live | — (not paced) | REALTIME_PENDING |

RSS does not grow over the hour. Peak RSS is not attributed between the generator and the receiver (KNOWN_ISSUES S17).

## 4. On a Raspberry Pi (SDR-PL-10)

Not run. The procedure and pass criteria are in `LAB_VALIDATION_HE.md`, test SDR-PL-10:

```bash
python -m m17link_sdr modem-bench --rate 250k 1M --seconds 30 --output bench_pi.json
```

```bash
python -m m17link_sdr modem-bench --rate 1M --mode realtime --seconds 60 --output bench_pi_rt.json
```

```bash
python -m m17link_sdr endurance --seconds 3600 --realtime --output endurance_pi.json
```

The JSON files record `is_raspberry_pi` and the board model from `/proc/device-tree/model`. Results without
`is_raspberry_pi: true` must not be reported as Pi results.

A rough expectation is not a measurement. A Pi 4 core is perhaps 3–5 times slower than this host core for numpy and C
work. If so, 1 MS/s with the modem would still sit at about 3–5× real time. That is the reason for the SDR-PL-10 pass
threshold of ≥ 3×.

## 5. Reproduce

```bash
m17link-sdr modem-bench --rate 250k 1M --seconds 20 --output throughput.json
```

```bash
m17link-sdr modem-bench --rate 250k 1M --seconds 20 --mode realtime --output realtime.json
```

```bash
m17link-sdr endurance --seconds 3600 --rate 1M --seed 2026 --output accelerated.json
```

```bash
m17link-sdr endurance --seconds 3600 --rate 1M --seed 17 --realtime --output realtime_1h.json
```
