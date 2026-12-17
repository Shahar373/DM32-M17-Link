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

| | Accelerated (seed 2026, corrected generator) | Real time (seed 17, before the correction) |
|---|---|---|
| Signal / wall time | 3601.0 s / 390.6 s (9.2× real time) | 3600.4 s / 3600.4 s (paced at 1.0×) |
| CPU share of real time | 10.8 % | 13.8 % |
| Clean texts decoded exactly | 1727 / 1727 | 1611 / 1611 |
| Texts through a dropout | 177 / 177 | 185 / 187 (decoding is allowed, not required) |
| Damaged transmissions accepted | 0 of 429 (221 truncated, 208 corrupted) | **1 flagged** of 401 (208 truncated, 193 corrupted): an exact, CRC-valid FEC recovery of a frame cut 10–15 ms before its end, not accepted damage (section 3.1) |
| False detections | 0 | 0 |
| Voice streams, frames missing | 291 / 291, 0 missing (19 375 frames) | 319 / 319, 0 missing (20 525 frames) |
| RSS first / last / max | 281 / 192 / 338 MB | 176 / 206 / 296 MB |
| Longest block | 17.2 ms | 17.3 ms |
| Max lag behind live | — (not paced) | 0.27 s |

RSS does not grow over the hour. Peak RSS is not attributed between the generator and the receiver (KNOWN_ISSUES S17).

### 3.1 The one flagged transmission in the real-time run

The real-time run (seed 17, generator at commit `090a77c`) flagged one transmission as "accepted damaged". It was
investigated, and the result is committed exactly as measured (`results/endurance/realtime_1h_1MSps.json`):

- **The transmission:** segment 1045, a *truncated* copy of the two-frame text `frame_boundary_24`.
- **Reproduced:** the same stream fed without pacing gives the same count, so this is not a timing effect.
- **Decoded alone:** the segment decodes to **exactly the transmitted payload with a valid CRC**. No wrong text was
  ever produced (0 false detections).
- **Cause:** the generator cut "at least 10 ms before the last payload frame ends". Measured over 20 seeds at CNR 18
  for each cut (SYNTHETIC, both receivers):

  | Missing from the end of the final frame | Decoded: baseline / modem | Wrong |
  |---|---|---|
  | 0 ms (only the EOT cut; n=100) | 99 / 99 % | 0 |
  | 2–6 ms | 100 / 100 % | 0 |
  | 8 ms | 60 / 65 % | 0 |
  | 10 ms | 40 / 45 % | 0 |
  | 12–15 ms | 5–10 % | 0 |
  | 20 ms or more | 0 / 0 % | 0 |

  Through the FEC, a frame missing its last 6–15 ms is usually still recoverable. The generator labelled those cuts as
  damage. The receiver behaved correctly; the label was wrong. This is the same kind of mislabelling as the EOT cut
  fixed earlier.
- **Fix:** the generator now cuts at least 20 ms (half a frame) before the end. The pass criterion is unchanged.
- **Replay:** the same seed-17 hour with the corrected generator (same segment schedule: 208 truncated, 193 corrupted)
  gives 0 damaged accepted and 0 false detections, with 1612 / 1612 exact
  (`results/endurance/accelerated_1h_1MSps_seed17_replay.json`, SYNTHETIC, not paced).
- **Accelerated seed-2026 column:** rerun with the corrected generator.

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
