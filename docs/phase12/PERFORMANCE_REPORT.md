<!-- SPDX-License-Identifier: MIT -->
# Phase 12 receiver performance

Measured with `python -m m17link_sdr bench` (SYNTHETIC IQ from the real encoder, the real decoder, 50 ms blocks, 13.16 s
of IQ with 22 messages per rate). The figures describe decoder throughput on these machines only, not RF sensitivity,
and not the operator's laptop. Run `bench` there for its own figures.

| Machine | Rate (S/s) | Faster than real time | CPU (share of one core) | Block p50 | Block p99 | Messages |
|---|---|---|---|---|---|---|
| Linux container, 4 cores, Python 3.13 | 250k | 39.5x | 2.5 % | 1.25 ms | 1.52 ms | 22/22 |
| | 1M | 17.9x | 5.6 % | 2.78 ms | 3.94 ms | 22/22 |
| | 2M | 8.7x | 11.6 % | 5.54 ms | 9.47 ms | 22/22 |
| Windows Server 2022 CI runner (AMD64), Python 3.12.10 | 250k | 24.4x | 4.1 % | 2.05 ms | 2.58 ms | 22/22 |
| | 1M | 9.8x | 10.2 % | 5.10 ms | 5.80 ms | 22/22 |
| | 2M | 6.2x | 16.2 % | 8.11 ms | 8.90 ms | 22/22 |

Windows source: the `windows-selftest` artifact of CI run 49329018992 (`sdr_bench_windows.json`), WINDOWS_CI_VERIFIED.

- At the recommended 250 kS/s the decoder uses about 4 % of one core on the Windows runner and handles a 50 ms block
  in about 2 ms, so a block is never late because of decoding.
- The WebSocket client parsed more than 5.13 MS/s of S16 IQ on Linux, above SDRconnect's 2 MS/s used here.
- The IQ regression dataset decodes at 22-25x real time at 250k on the Windows runner (`sdr_dataset.txt`).
- Memory: bounded. Decoder events are not kept (`keep_events=False`), the message list keeps the last 200, the
  Telegram queue is bounded (`queue_max`), and IQ recording stops at 600 s or 2 GB.

Not measured: the operator's laptop, real SDRconnect latency and drop behaviour, and USB overflows on a real RSP1A or
RSP1B.
