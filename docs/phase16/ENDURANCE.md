# Phase 16H — integrated endurance run (60 minutes, SIMULATED)

**Not Raspberry Pi numbers.** Every number here comes from the machine below: x86-64 development container, 4 CPUs,
Linux 6.18, Python 3.13.18. The 24-hour run on a Pi is `tools/phase16/pi_endurance_24h.sh`; it is NOT VERIFIED (K15).

## What ran

```bash
python tools/phase16/endurance.py --minutes 60 --out docs/phase16/data/endurance
```

Data: [endurance.json](data/endurance/endurance.json) (120 samples) and [endurance.md](data/endurance/endurance.md).

Run: 2026-12-14 23:29 → 2026-12-15 00:29 UTC, 60.01 minutes.

The harness started three processes, the way `tools/demo/launch_demo.py` starts them:

| Process | Mode |
|---|---|
| Gateway | `demo --scenario`: simulated radios and stations, continuous scenario traffic |
| Station Map | `--demo`: simulated moving stations |
| Home Station | `demo`: simulated receiver and mock Telegram, linked to the map |

Everything was offline and on loopback; nothing was transmitted.

**Measurements:**
- **Every 5 s:** it read each application's API the way a dashboard does. That is 5 probes, 720 times each.
- **Every 30 s:** it read each process from `/proc`: RSS, threads, open file descriptors, CPU time, and the size of each data folder.

**Other load during the run.** The machine was not idle: other development work ran alongside, including the screenshot gallery, which starts three more application instances and a browser (00:07–00:11 UTC). Latency maxima include that interference.

## Results

| Process | RSS start → end | RSS max | RSS slope, 2nd half | Threads | Open fds | CPU (avg of 1 core) | Data folder start → end |
|---|---|---|---|---|---|---|---|
| Gateway | 76.9 → 77.5 MB | 77.5 MB | +0.37 MB/h | 24 → 23 | 10 → 10 | 12.1 % | 0.4 → 3.3 MB |
| Station Map | 53.6 → 57.4 MB | 57.4 MB | +1.2 MB/h | 3 → 3 | 11 → 11 | 0.61 % | 0.2 → 8.9 MB |
| Home Station | 59.3 → 63.2 MB | 63.3 MB | +0.39 MB/h | 11 → 12 | 12 → 15 | 0.75 % | 0.3 → 17.7 MB |

RSS start and end are the mean of the first and last tenth of the samples.

| API probe | n | p50 ms | p95 ms | p99 ms | max ms |
|---|---|---|---|---|---|
| Gateway status | 720 | 4.05 | 7.08 | 23.79 | 29.5 |
| Gateway messages (50) | 720 | 3.87 | 6.48 | 23.29 | 26.15 |
| Station Map stations | 720 | 2.47 | 3.25 | 4.04 | 5.11 |
| Home Station stations | 720 | 3.33 | 22.14 | 24.0 | 26.94 |
| Home Station messages (50) | 720 | 4.93 | 23.65 | 25.24 | 27.82 |

**Errors: 0.** No process exited or restarted, and no probe failed in 3,600 requests.

## Reading the numbers

**Memory.** Station Map RSS (KB) over the run:

| Minute | 0 | 8 | 15 | 22 | 30 | 38 | 45 | 53 | 60 |
|---|---|---|---|---|---|---|---|---|---|
| RSS | 53,732 | 55,844 | 57,092 | 57,948 | 58,236 | 58,316 | 58,700 | 58,728 | 58,756 |

- Growth is fast at first and then flattens: +4.5 MB in the first 30 minutes, +0.5 MB in the last 30.
- This matches the in-process probe ([PERFORMANCE.md](PERFORMANCE.md) §2): the dedupe cache fills up to its cap, and per-station history goes to the database, not to memory.
- Home Station and Gateway grow by under 0.4 MB/h in the second half.
- No leak signature appeared within 60 minutes. Longer runs are the 24 h Pi script's job.

**Databases.**
- The data folders grow with the simulated traffic, as designed: messages, positions and the audit log are kept until retention removes them.
- The Home Station grew 17.4 MB in an hour. It received a message every few seconds from the simulated receiver, which is far more than a real channel. Its retention settings bound this over days. A full retention cycle was not reached in 60 minutes.

**File descriptors.**
- Gateway and Station Map: constant.
- Home Station: 12 for 119 samples, then 15 at the last sample. One sample is not a trend.
- To be checked in the 24 h run (HW-P4), which samples for longer.

**CPU.**
- The Gateway demo process also runs the simulation world: the simulated radios and stations and the scenario traffic generator. Its 12 % is therefore not the CPU of a gateway serving a real radio.
- Map and Home Station stay under 1 % of one core.

**Latency.**
- p95 is below 8 ms for the Gateway and the map.
- The Home Station p95 (about 22 ms) and the p99s near 24 ms were not traced to a cause. Interference from the other work on the machine is the likely one, but this run cannot separate it from the applications' own pauses (for example, SQLite checkpoints).
- No probe took more than 30 ms.

## WebSocket latency (separate run)

```bash
python tools/phase16/ws_latency.py --n 400 --out docs/phase16/data/perf
```

Data: [ws_latency.json](data/perf/ws_latency.json). This run used the Gateway demo on loopback, after the endurance run, on the same machine.

- 400 radio messages were sent with `POST /api/v1/messages`. Each one waits for an operator authorization that never comes, so nothing is "sent".
- The tool timed the REST answer and the dashboard WebSocket's `message.queued` event.

| | n | p50 ms | p95 ms | p99 ms | max ms |
|---|---|---|---|---|---|
| REST round trip | 400 | 5.12 | 7.49 | 11.24 | 25.09 |
| REST → WebSocket event | 400 | 4.32 | 6.75 | 10.42 | 23.51 |

- 400/400 events arrived; 0 errors.
- The run is paced at 3.5 requests/s because the API limits each token to 240 requests per minute.
- An unpaced first run got HTTP 429 from request 241 onward: 160 requests refused, none lost silently. That is the limit working as designed (`api.rate_limit_per_min`), not a fault.
