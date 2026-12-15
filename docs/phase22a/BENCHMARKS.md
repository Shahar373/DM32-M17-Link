# Benchmarks (Phase 22A.7)

Evidence: **HOST** only. Environment: Intel Xeon @ 2.30 GHz, 4 cores, shared cloud container, Linux 6.18 x86-64,
Python 3.13.18, numpy 2.5.5, gcc -O2. **These numbers say nothing about the DM-32UV** (C-SKY CK803S, no FPU, different
memory system). Raw data: `research/audio-lab/results/benchmarks.{json,md}`; rerun with
`python research/audio-lab/run_studies.py bench` or `python -m audiolab bench`.

Method: 10 s of synthetic speech, 30 passes, per-frame wall-clock timing (`perf_counter_ns` in Python,
`CLOCK_MONOTONIC` in C), 15,000 frames (3200) / 7,500 frames (1600) per row. Initialisation: 200 (C) / 50 (Python)
create+destroy pairs. Maxima include scheduler noise of a shared machine; use median/p95/p99.

## Native C (`tools/audio-lab/build/native/al_bench`), µs per frame

| Impl | Mode | Encode median / p95 / p99 / max | Decode median / p95 / p99 / max | Round trip mean / median / p99 |
|---|---|---|---|---|
| c2fx (radio code) | 3200 | 31.1 / 48.1 / 73.1 / 692 | 55.2 / 83.6 / 109.3 / 566 | 92.8 / 88.9 / 160.5 |
| c2x1600 (radio code) | 1600 | 53.3 / 79.2 / 99.1 / 1726 | 74.6 / 118.6 / 143.7 / 2234 | 138.6 / 128.1 / 229.6 |
| reference c7d739e | 3200 | 32.5 / 47.0 / 57.6 / 481 | 18.3 / 28.7 / 39.5 / 274 | 54.7 / 50.9 / 87.3 |
| reference c7d739e | 1600 | 64.1 / 90.4 / 111.7 / 3920 | 36.6 / 57.2 / 72.7 / 2043 | 109.6 / 101.7 / 180.7 |

## Python call path (what the lab experiences), µs per frame

| Backend | Mode | Encode median / p99 | Decode median / p99 | Round trip mean | CPU share of real time |
|---|---|---|---|---|---|
| reference (pycodec2) | 3200 | 31.9 / 69.4 | 21.2 / 49.2 | 59.3 | 0.30 % |
| reference (pycodec2) | 1600 | 61.8 / 106.0 | 41.4 / 81.7 | 110.6 | 0.28 % |
| radio-fx (ctypes) | 3200 | 34.8 / 66.1 | 54.2 / 87.0 | 94.5 | 0.47 % |
| radio-fx (ctypes) | 1600 | 61.8 / 104.3 | 82.5 / 142.9 | 152.8 | 0.38 % |
| ref-pinned (ctypes) | 3200 | 40.0 / 67.2 | 24.7 / 49.2 | 69.1 | 0.35 % |
| ref-pinned (ctypes) | 1600 | 72.0 / 104.6 | 43.9 / 74.4 | 122.0 | 0.30 % |

Initialisation (median, create+destroy): reference 16.2 µs (C) / 16–21 µs (Python); c2fx/c2x1600 0.11–0.14 µs (C:
a `calloc` + `memset`; on the radio the state is static) / 1.2–1.3 µs (Python).

## Observations

1. On x86 with an FPU, the float reference decoder is ~3× faster than the fixed-point c2fx decoder; the fixed-point
   code is written for a CPU without FPU, where the ARM proxy shows it at 5.7× (3200 decode) fewer instructions than
   the reference (CODEC_AUDIT §5). **Desktop speed ranking does not transfer to the radio.**
2. 1600 costs ~1.5× a 3200 frame but covers 40 ms instead of 20 ms: per second of audio 1600 is cheaper on the host
   (≈ 3.5 ms/s vs 4.6 ms/s round trip for c2fx).
3. The lab spends < 0.5 % of one desktop core on the codec; whole-file analysis time is dominated by metrics and
   spectrograms (≈ 0.3–0.6 s for 6 s of audio).

## Compatibility with historical on-radio diagnostics

| Quantity | Host (this phase) | Radio (historical, HARDWARE) | Comparable? |
|---|---|---|---|
| c2fx 3200 decode | 55 µs median | 14.7 ms avg / 18.7 ms peak (third party) | No: different CPU class. Ratio ≈ 270× |
| c2x1600 decode per 20 ms half | ≈ 37 µs (half of 74.6) | ≈ 1.17–1.21 M ticks mean, peaks 1.5–2.0 M ticks; ms conversion assumes an unmeasured 84 MHz counter | No; the radio figure itself is unresolved (K1) |
| Golden CRCs | c2fx first-frame known answer and lab golden SHA-256 pass | radio golden CRCs `0xa64ba7a2`, `0xdf13a4ab` pass | Different vectors; both check bit exactness |

## Code size and stack

Standalone C-SKY cross-compilation was **not possible here** (no C-SKY toolchain in this container; the pinned image
`rfoundry-csky-gcc14` is not available offline). The repository's existing CSKY-BUILD figures remain the reference
(CODEC_AUDIT §5: fx3200 full 30,866 B text at -O2, fx1600 full 38,858 B; stack 776–1,036 B per call). Host x86-64
figures are in [MEMORY_BUDGET.md](MEMORY_BUDGET.md).
