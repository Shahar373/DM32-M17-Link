# Performance and memory

**Where measured:** x86-64, 4 CPUs, 16 GB RAM, Linux 6.18, Python 3.12.3, in a container. **Not a Raspberry
Pi.** A Pi 5 is slower per core and has less memory, so treat these numbers as relative, and as a baseline for the
operator's runs (24H_SOAK.md). Each run measured the station and the receiver worker as **separate processes** from
`/proc` (RSS, anonymous memory, threads, file descriptors, CPU). The worker used the SDR receiver's SYNTHETIC IQ
source in real time, with the offline mock Telegram. No hardware, no network.

Raw results: [perf-results/](perf-results/). Reproduce:

```bash
python3 tools/home_station/perf.py --scenarios all --out DIR
```

```bash
python3 tools/home_station/perf.py --scenarios soak --soak-minutes 60 --out DIR
```

## Short scenarios (final code, nothing else running)

| Scenario | Result |
|---|---|
| startup | API ready in **0.54 s**; first message ingested **1.29 s** after start; RSS station 53 MB, worker 87 MB |
| steady (60 s, one message every ~1 s) | station 53 MB, 0.3% CPU; worker 3% CPU |
| api (60 s, 8 endpoints in a loop) | 2 996 requests, 0 errors; p50 **8.7 ms**, p95 13.8 ms, p99 17.5 ms; station 16% CPU |
| ws (20 WebSocket clients + API) | 5 500 events delivered, 0 resyncs, 0 errors; station 58 MB |
| slow_ws (10 deliberately slow clients) | other clients unaffected (API p95 9.2 ms); 0 errors; bounded queues held |
| burst | **20 000 messages ingested in 12.0 s (1 669 msg/s)**, all of them; station 63 MB afterwards |
| large_db (200 000 messages, 80 MB database) | start 0.41 s; message list 5 ms; callsign filter 5 ms; Hebrew text search 6 ms; free-text search 72 ms; state filter 76 ms; conversations **361 ms**; 20 pages of 200 in 0.22 s; backup 4.5 s (22 MB archive); station RSS 58 MB |
| worker_kill (SIGKILL ×3) | dashboard showed "not responding" after **~10 s**; receiving again after **~12 s**; **0 duplicate rows**; one interrupted-session event each |
| telegram_outage (mock API down, then up) | queue peaked at 190; drained fully afterwards; 197 forwarded, 15 filtered (not on the allow-list), 0 queue overflows, 0 uncertain |
| profile_b (real gateway code, simulated radio) | all gateway messages ingested; API p95 4.4 ms; gateway 72 MB, station 57 MB |

The 60-second scenarios report a memory "slope". Without a warm-up it is meaningless and is not used below.

## Memory investigation

### Run 1: 60 min soak, before the fix

Mixed load: API polling, 4 WebSocket clients (1 slow), the worker killed with SIGKILL every 15 min, a backup every
20 min, samples every 10 s, 10 min warm-up. Results: 3 197 messages, 3 600 API requests with 0 errors (p50 4.8 ms,
p99 31 ms), 65 420 WebSocket events, 0 resyncs, **0 duplicate rows**, database integrity ok.

* **Station:** 52.6 → 60.1 MB, flat in the last quarter (59.99 → 60.07 MB over the final 15 min). Threads 8, fds
  14–16. This run started before several ingest fixes (see note), so the station is re-measured in run 2.
* **Receiver worker:** RSS climbed within each worker lifetime, from 87 MB to a **plateau of ~297 MB** after ~10 min
  (1 500 → 1 800 s: 296.7 → 297.1 MB), and fell back at every kill. The reported "slope" (31 MB/h) is an artefact
  of the restarts. A plateau near the unit's `MemoryHigh=300M` was still not acceptable.

### Cause, measured in-process

`make_source` + `ReceiverRun` (the reused receive path), driven as fast as possible for 90 s, ~17 000 blocks and
136 synthetic sessions, with `tracemalloc`:

| | RSS | Python heap (traced) |
|---|---|---|
| after warm-up (400 blocks) | 155 MB | 14.4 MB |
| end | 172 MB | 14.5 MB (peak 322 MB while a scene was generated) |
| after `malloc_trim(0)` | **68 MB** | — |

The Python heap is flat, so nothing is accumulating. `MALLOC_ARENA_MAX=2` made no difference. The RSS is memory
that glibc keeps after the receive path frees large short-lived numpy arrays, and returns only on a trim. **This is
not a leak** in `sdr/` or in the home station. The probe is `tools/home_station/mem_probe.py many 90`.

**Fix** (in the home station's own worker; `sdr/` is unchanged): the worker calls `malloc_trim(0)` every 60 s from
its heartbeat thread and after every session (glibc only; elsewhere a no-op).

### Run 2: 60 min soak, final code

Same load and settings as run 1, on the final code, with nothing else running. Results: 3 195 messages, 3 600 API
requests with **0 errors** (p50 4.9 ms, p95 8.2 ms, p99 31 ms, max 55 ms), 65 404 WebSocket events to 4 clients
(1 slow), **0 resyncs, 0 duplicate rows**, database integrity ok, 2 backups taken during load, 3 worker SIGKILLs
recovered.

**Station:** 52.8 MB at start, 56.4 MB after the 10 min warm-up, 60.7 MB at the end. It was flat for the last 20
minutes (60.52 → 60.72 MB), with 8 threads throughout and 14–16 file descriptors. The growth during the first
40 minutes is SQLite's page cache and the allocator filling as the database grows to 2.6 MB. A 60 min run cannot
show whether that stays flat over days. That is what the 24 h soak is for.

**Receiver worker**, minimum / median / maximum RSS per 5-minute window, before and after the trim:

| minutes | 0 | 5 | 10 | 15 | 20 | 25 | 30 | 35 | 40 | 45 | 50 | 55 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| run 1 (no trim) | 87/212/248 | 119/255/297 | 139/222/258 | 87/213/237 | 237/255/297 | **297/297/297** | 87/213/297 | 249/261/297 | **297/297/297** | 87/213/297 | 125/249/273 | 155/250/262 |
| run 2 (trim) | 54/141/236 | 104/197/272 | 80/156/249 | 54/148/235 | 104/202/259 | 104/153/248 | 54/139/234 | 84/196/272 | 92/153/248 | 54/130/234 | 92/190/272 | 93/155/249 |

Without the trim, the worker sat at a 297 MB plateau for whole windows. With it, the RSS returns to 54–104 MB
every few minutes, and the same pattern repeats in each 15-minute worker lifetime (maxima 272, 259, 272, 272 MB)
with no upward drift. **Conclusion:** no accumulation was measured in either process after warm-up, over 60 minutes
on x86-64. What remains are transient peaks of up to 272 MB between trims. They come from the receive path's
temporary arrays. The SYNTHETIC source adds to them: it renders a new ~12 MB scene, about 70 MB at peak while it is
generated, for every short session. A real SDR source streams instead. The peak stays below the worker's
`MemoryHigh=300M`, but not by much. Watch it on the Pi (`soak_24h.sh --installed`) before deciding whether to trim
more often or to raise the limit.

## Limits that follow from this

* `MemoryHigh` / `MemoryMax`: station 200M / 300M (measured ≤ 61 MB), worker 300M / 450M (measured peaks ≤ 272 MB
  with the synthetic source). `MemoryHigh` makes the kernel reclaim memory, it does not kill. Re-check on the Pi with
  `soak_24h.sh --installed`.
* The conversations query on 200 000 messages takes ~0.36 s. It is fine for a dashboard, and an index can be added
  if a Pi measurement shows it is slow there.
* CPU on x86-64 was low (station ≤ 16% under constant API polling, worker ~3%). The Pi 5's Cortex-A76 cores are
  slower. The DSP in the worker, not the station, will be the part to watch.

## Note on run 1

Run 1 started before these station fixes were made: dedup by message time, session order by first event, cache
pruning, heartbeat redaction, the disk-full event order. Its station numbers are therefore not those of the final
code. Run 2 is the measurement of record.
