# Phase 16.2I: endurance and scale runs

**Label: SIMULATION** on HOST (Linux x86-64 container, 4 CPUs, Python 3.12.3). All three services ran offline on
loopback: Gateway demo (simulated world), Station Map demo, Home Station demo (simulated receiver, mock Telegram).
No radio, SDR, serial port or network. **These are not Raspberry Pi numbers.**

Harness: `tools/phase16_2/endurance_v2.py`. It applies an active workload:
- synthetic position reports to the Station Map: normal, duplicate, late, invalid and no-fix;
- Gateway messages;
- polling of every read endpoint;
- page refreshes with their static files;
- message-list pagination walks;
- live WebSocket clients on the map and on Home, reconnected every 5 minutes;
- a Station Map restart every 20 minutes;
- a Home Station fault every 7 minutes (disconnect, reconnect, Telegram outage/restore/timeout, burst, crash,
  restart).

## Conditions, read before comparing numbers

- **Baseline** = the unmodified `4f93987` tree, in an isolated copy. **After** = the branch at `9ae9c43`, in an
  isolated copy. That commit holds every 16.2 change to the services' runtime code that the runs exercise. Later
  commits change Windows-only paths, Studio, tests and docs.
- The two runs **overlapped**: baseline 14:59–16:59 UTC, after 15:37–17:37 UTC. From about 15:50 the five 6-minute
  scale runs, the local test suites and the gallery tools ran as well. So the runs shared the 4 CPUs with other work.
  Latencies and CPU include that contention for both runs, in partly different amounts. Compare medians; do not
  read p99/max differences as effects of the code.
- Ports: baseline 18117/18517/18120, after 18317/18717/18320. Separate data folders.

Data: [data/endurance_baseline120.json](data/endurance_baseline120.json),
[data/endurance_after120.json](data/endurance_after120.json) (summaries with every sample);
scale: [data/scale_runs.json](data/scale_runs.json).

## 120 minutes, 100 stations, 10 reports/s, with interruptions

| | Baseline `4f93987` | After `9ae9c43` |
|---|---|---|
| Completed | yes, 120.0 min | yes, 120.0 min |
| Reports sent / batches | 79 249 / 34 223 | 79 270 / 34 291 |
| Outcomes (position / duplicate / late / rejected / no fix) | 67 578 / 7 251 / 2 189 / 718 / 1 513 | 67 571 / 7 272 / 2 185 / 723 / 1 519 |
| Map restarts (planned) | 5, every one back in 0.62 s, stations restored by 0.65 s | 5, same |
| Home faults (planned) | 17, all answered 200 | 17, all answered 200 |
| API errors | 1 (station detail 404 at t = 1.2 s, before the first report of that station) | 1 (same) |
| Map WebSocket probes delivered | 1395 / 1395 | 1394 / 1394 |
| Map WebSocket latency p50 / p95 / max (ms) | 130 / 240 / 5284 | 127 / 241 / 5284 |
| Home WebSocket events / resyncs | 31 451 / 76 | 30 445 / 81 |
| Home pagination: items / duplicate ids | 138 323 / 0 | 138 323 / 0 |
| Gateway pagination: items | 4 340 | 4 340 |
| Exit codes at the end (gateway / map / home) | 0 / −15 / 0 | 0 / −15 / 0 |

How to read the special figures:
- **Map WebSocket latency:** the map coalesces live updates every 0.25 s (`broadcast_interval_s`), so 0–250 ms is
  expected. The 5.3 s maximum is a probe sent while the map was restarting.
- **Home resyncs:** this is the designed slow-client path after the demo's scripted 300-message bursts, not lost
  data. See N11 in [KNOWN_ISSUES_REVIEW.md](KNOWN_ISSUES_REVIEW.md).
- **Map exit −15:** a graceful shutdown; uvicorn re-raises the signal (N12).

### Processes

| Service | RSS first → last (MB) | RSS max | Floor slope (MB/h) | fds | threads | CPU mean / max % of a core | Data folder (MB) |
|---|---|---|---|---|---|---|---|
| Gateway, baseline | 68.7 → 76.3 | 76.3 | 2.49 | 10–11 | 23–25 | 14.4 / 16.3 | 0.4 → 5.7 |
| Gateway, after | 68.6 → 76.1 | 76.1 | 2.40 | 10–11 | 23–25 | 14.5 / 17.4 | 0.4 → 5.7 |
| Station Map, baseline | 51.7 → 60.3 | 62.2 | 1.01 | 12–13 | 4–11 | 3.0 / 3.5 | 0.2 → 38.8 |
| Station Map, after | 51.9 → 59.5 | 60.4 | 0.77 | 12–13 | 4–8 | 3.0 / 3.4 | 0.2 → 36.3 |
| Home Station, baseline | 57.5 → 64.9 | 64.9 | 1.24 | 13–16 | 12 | 1.5 / 6.0 | 0.3 → 32.1 |
| Home Station, after | 57.8 → 65.5 | 66.6 | 0.86 | 13–17 | 12 | 1.3 / 3.9 | 0.3 → 33.0 |

**Lowest RSS in each 10 minutes (MB), after run:**
- **Gateway:** 68.6, 71.0, 72.5, 73.8, 74.2, 74.4, 74.7, 74.8, 75.1, 75.4, 75.6, 75.8.
- **Station Map:** 51.9, 59.3, 53.5, 58.7, 53.5, 59.3, 55.5, 59.4, 55.6, 59.0, 55.6, 59.3. The saw-tooth comes from
  the restarts every 20 minutes.
- **Home Station:** 57.8, 63.1, 64.6, 65.1, 65.3, 65.8, 65.9, 65.7, 65.2, 65.3, 65.5, 65.5.

**Conclusion:**
- **Home Station:** flat after the first 30 minutes. No sign of a leak.
- **Station Map:** bounded by its restarts. The lowest value between restarts is stable at 53–56 MB.
- **Gateway:** still rising at the end, by about 0.2–0.3 MB every 10 minutes, in **both** runs. So the rise predates
  16.2. The steps shrink, which looks like caches filling, but 2 hours cannot tell that apart from a slow leak.
  **Open:** decide it with a 24 h run (`pi_validation.py`, HARDWARE_CHECKLIST P1/P2, or `--simulated` on HOST).
- **Descriptors and threads:** no growth in any service.

### Latency (ms, p50 / p95), same workload

| Probe | Baseline | After |
|---|---|---|
| Home `/messages?limit=50` | 6.45 / 8.92 | **4.13 / 5.75** |
| Home message pagination walk (per page) | 11.10 / 15.75 | **6.85 / 9.14** |
| Home `/receiver` | 41.49 / 64.33 | **5.10 / 59.96** |
| Home `/stations` | 3.23 / 4.62 | 2.88 / 4.08 |
| Home `/overview` | 8.62 / 12.69 | 8.19 / 12.47 |
| Home `/system` | 13.58 / 18.12 | 13.47 / 16.85 |
| Map ingest batch | 3.71 / 5.33 | 3.74 / 5.32 |
| Map `/stations` (107 stations) | 14.10 / 22.80 | 14.13 / 22.85 |
| Map history, one station | 10.01 / 18.14 | 9.53 / 18.45 |
| Gateway `/messages` | 8.38 / 12.21 | 8.18 / 12.08 |
| Gateway `/status` | 4.78 / 7.55 | 4.72 / 7.08 |

Home Station read endpoints improved under load, as the in-process probe predicted (PERFORMANCE.md). Station Map
and Gateway are unchanged, as expected: their query paths were not modified.

## Scale runs: 6 minutes each, no interruptions

Same harness with `--no-interruptions`. Reports per second = stations / 10. Ports 18417/18817/18420. The scale runs
also overlapped the two long runs.

| Stations | Reports/s | Completed | Reports sent | RSS max MB (map / gw / home) | CPU % (map / gw / home) | Map `/stations` p50 / p95 ms | Map single-station p95 ms | Map WS p95 ms | WS probes delivered | API errors |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | yes | 397 | 55 / 70 / 61 | 1 / 12 / 1 | 2.6 / 4.0 | 4.5 | 234 | 72/72 | 1* |
| 10 | 1 | yes | 394 | 54 / 70 / 60 | 1 / 12 / 1 | 3.7 / 5.3 | 4.3 | 235 | 72/72 | 1* |
| 50 | 5 | yes | 1 979 | 56 / 70 / 61 | 3 / 12 / 1 | 8.5 / 13.2 | 3.8 | 235 | 71/71 | 1* |
| 500 | 50 | yes | 19 843 | 68 / 70 / 61 | 5 / 12 / 1 | 57.2 / 96.8 | 3.7 | 236 | 71/71 | 1* |
| 1000 | 100 | yes | 39 562 | 71 / 70 / 60 | 9 / 13 / 1 | **135.2 / 200.0** | 4.5 | 241 | 71/71 | 1* |

\* The same early station-detail 404 as in the long runs.

Findings:
- Every size completed with **no lost WebSocket probe** and no service error.
- Ingest keeps up at 100 reports/s, using 9 % of a core for the map.
- **Map `/stations` grows linearly with the station count**: it returns every station, about 135 µs each. At 1000
  stations a page refresh costs 135 ms p50 and 200 ms p95. Acceptable for a refresh, but a 1000-station deployment
  should use paging or a bounding-box filter. Open, not changed in 16.2 (it would change the API). Tracked here and
  in [HANDOFF.md](HANDOFF.md).
- Memory grows modestly with stations: the map from 55 to 71 MB at 1000 stations.

## Not covered

- A Raspberry Pi 5.
- A 24-hour duration.
- A real browser kept open for hours.
- Real radio traffic.

See [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md) P1–P3.
