# Station Map performance (Phase 13A)

Every figure here was measured in this session, on the machine below, with the tools in `tools/station_map/`.
**No figure is a Raspberry Pi figure**, and none should be read as one (§5).

## 1. Environment

| Item | Value |
|---|---|
| Machine | cloud container, Linux 6.18 x86_64, 4 vCPU "Intel Xeon Processor @ 2.10GHz", 15.7 GB RAM, no GPU |
| Python | 3.13.18 (SQLite 3.53.1); tests also run on 3.12.3 (SQLite 3.45.1) |
| Browser | headless Chromium (Playwright), software rendering, Node v22 |
| Server | `python -m m17link_station_map serve --demo --scenario <s>`, 127.0.0.1, defaults (`broadcast_interval_s` 0.25, history of simulated stations on, retention 24 h) |

**Overlap disclosure.** The endurance run after the fix (§2.2) shared the 4 vCPUs with the browser check and the
ingest benchmark for part of its first 10 minutes, and with a 7-second test-suite run near minute 13. Its CPU and latency maxima are therefore pessimistic, not
optimistic.

## 2. Server under load: `perf_run.py`

`perf_run.py` starts the server in a fresh data folder. It keeps one live WebSocket client (the page's feed)
connected. About once a second (with ±50 % jitter, so it does not lock to the broadcast tick) it sends one probe
report through the authenticated WebSocket ingest and measures how long it takes to reach the live feed. Every
10 s it samples the server's CPU, RSS (`/proc`), database size (main file + WAL) and diagnostics.

Latency is dominated by the deliberate coalescing of updates into one broadcast every 0.25 s. A median near
125 ms is half of that interval, not processing time.

```bash
python tools/station_map/perf_run.py --scenario hundred --minutes 30 --sample-every 10 --out endurance.json
```

```bash
python tools/station_map/perf_run.py --summary endurance.json
```

### 2.1 Endurance run 1: 100 stations, 30 min (before the fix) — found a memory leak

| Metric | Value |
|---|---|
| Load | 101 stations (100 + probe), 42,434 events accepted, 23.6 events/s, 36,714 history points |
| CPU (one core = 100 %) | mean 2.2 %, p95 2.5 %, max 3.0 % |
| **RSS** | **52.4 → 95.6 MB, still rising** (mean 64.0 MB in the first half, 82.7 MB in the second) |
| Database (main + WAL) at 30 min | 30.5 MB |
| Probe → live feed | p50 127.5 ms, p95 243.1 ms, p99 252.5 ms, max 260 ms; 1,788 probes, 0 lost |
| Broadcast | max 27.4 ms; 7,039 deltas, mean 7.8 kB, max 22.9 kB; snapshot 4.9 ms; 0 clients dropped |
| Simulator tick | max 63.5 ms |

The cause was the engine's in-memory dedupe set. It kept every key for the full dedupe horizon of one hour:
up to 3 text keys per event. At 23.6 events/s that is about 250,000 keys per hour, which accounts for the
growth seen. The database's `seen` table had the same problem on disk: in a benchmark it took 8.2 MB of the
12 MB database, because it used text keys in a rowid table.

**Fix** (`engine.py`, `store.py`, database schema 2):
* Memory keeps only the keys of the last **2 minutes**, at most **20,000**, in an ordered dict. Older keys are
  looked up in the database, which still covers 1 hour, so a duplicate after a restart is still caught.
* The database stores **16-byte BLAKE2b hashes** in a `WITHOUT ROWID` table: about 94 bytes per key on disk. A version-1 database is upgraded on open; its stations and history are kept.
* Tests: `test_dedupe_memory_is_bounded_and_database_still_catches_duplicates`,
  `test_v1_database_is_upgraded_and_keeps_stations`.

### 2.2 Endurance run 2: 100 stations, 30 min (after the fix)

Same command, same scenario, final code. Raw results: `perf-results/endurance-hundred-30min-after-fix.json`
(and `…-before-fix.json` for run 1).

| Metric | Run 1 (before) | **Run 2 (after)** |
|---|---|---|
| Events accepted / rate | 42,434 / 23.6 per s | 42,425 / 23.6 per s |
| History points at 30 min | 36,714 | 36,711 |
| CPU mean / p95 / max | 2.2 / 2.5 / 3.0 % | 2.3 / 2.5 / 2.9 % |
| **RSS start → end** | 52.4 → **95.6 MB**, rising | 52.5 → **60.8 MB**, flat |
| RSS mean, 1st half / 2nd half | 64.0 / 82.7 MB | 59.0 / 60.3 MB |
| **Database (main + WAL) at 30 min** | 30.5 MB | **22.6 MB** |
| Probe → live feed p50 / p95 / p99 / max | 127.5 / 243.1 / 252.5 / 260 ms | 128.4 / 243.4 / 253.0 / 271 ms |
| Probes / lost | 1,788 / 0 | 1,788 / 0 |
| Broadcast max | 27.4 ms | 12.8 ms |
| Simulator tick max | 63.5 ms | 44.5 ms |
| Deltas: count, mean, max size | 7,039, 7.8 kB, 22.9 kB | 7,041, 7.8 kB, 23.3 kB |
| Snapshot | 2.9 kB, 4.9 ms | 2.9 kB, 5.3 ms |
| Live clients dropped | 0 | 0 |

RSS during run 2, sampled every 3 minutes: 52.5 MB (10 s), 59.1, 59.1, 59.9, 60.0, 60.1, 60.6, 60.7, 60.0, 60.0,
60.8 MB (30 min). It reaches its working size within about 3 minutes and then stays within ±1 MB. The database
grows linearly with history (≈ 0.65 MB per minute here, of which roughly half is dedupe keys, all still inside their 1-hour window at 30 minutes). The 24 h retention bounds it (§3).

### 2.3 Short runs by size (after the fix, 3 minutes each, run one after another)

Raw results: `perf-results/short-*-3min.json`. These are short runs, so RSS is not yet at its working size.
Use them for comparison between sizes, not as steady-state values.

| Scenario | Report interval | Reports/s | CPU mean / p95 | RSS start → 3 min | DB at 3 min | Probe → live p50 / p95 / max | Delta mean / max size | Broadcast max | Sim tick max |
|---|---|---|---|---|---|---|---|---|---|
| `ten` (10) | 3 s | 4.7 | 1.0 / 1.2 % | 51.1 → 53.2 MB | 4.5 MB | 148 / 246 / 254 ms | 2.1 / 5.3 kB | 5.6 ms | 9.1 ms |
| `hundred` (100), first 3 min of run 2 | 5 s | 23.6 | ≈2.3 % | 52.5 → 59.1 MB | 6.4 MB | (see §2.2) | 7.8 / 23 kB | — | — |
| `five-hundred` (500) | 5 s | 113.8 | 6.1 / 6.8 % | 56.6 → 68.3 MB | 14.2 MB | 154 / 249 / 256 ms | 30.7 / 56.6 kB | 11.1 ms | 32.1 ms |
| `thousand` (1000) | 10 s | 115.4 | 8.2 / 9.0 % | 58.4 → 71.6 MB | 15.2 MB | 131 / 247 / 270 ms | 31.5 / 51.5 kB | 17.2 ms | 93.6 ms |

No probe was lost and no live client was dropped in any run. The simulator runs inside the server process, so
its tick time is included in the CPU figures. A real deployment without the simulator does less work for the
same report rate.

## 3. Ingest throughput of the core: `bench_ingest.py`

In-process, no network: parse, validate, engine, SQLite WAL, with history on. The reports come from the
deterministic 500-station simulator.

```bash
python tools/station_map/bench_ingest.py --events 20000
```

| Batch size | Events | Events/s | Batch time median / max | DB after checkpoint |
|---|---|---|---|---|
| 1 | 4,000 | 4,576 | 0.16 / 8.1 ms | 2.33 MB |
| 25 | 20,000 | 5,045 | 3.85 / 22.6 ms | 8.66 MB |
| 250 | 20,000 | 6,754 | 36.1 / 66.8 ms | 8.66 MB |

On-disk cost (SQLite `dbstat`):
* **~180 bytes per history point**, including indexes;
* **~94 bytes per dedupe key**, with up to 3 keys per report, kept for 1 hour.

The 100-station demo produces about 24 reports/s, roughly 200 times less than the measured throughput.

### Database growth estimate

| Load | History (24 h retention) | Dedupe keys (1 h) |
|---|---|---|
| 100 simulated stations as in §2 (23.6 reports/s, 20.4 history points/s) | 1.76 M points ≈ **320 MB** at steady state | ≈ 85 k reports × ≤3 keys ≈ **≤24 MB** |
| 10 real stations, one report every 30 s | 28.8 k points ≈ **5 MB** | < 1 MB |

History of **real** stations is off by default (PRIVACY.md). Retention and `max_points_per_station` are
configurable. Pruning runs every minute; SQLite reuses freed pages, so the file stops growing at steady state
but does not shrink without `VACUUM`.

## 4. Browser: `ui_check.js`

```bash
NODE_PATH=$(npm root -g) node tools/station_map/ui_check.js
```

This is the same run that produced the screenshots. Results are in
`docs/development/ui-previews/station-map/ui-metrics.json`. Headless Chromium without a GPU is slower than a
desktop browser.

| Scenario | First snapshot render | Delta apply mean / max | Frames/s | JS heap | DOM nodes | Report → shown on page, p50 |
|---|---|---|---|---|---|---|
| demo (6) | 0.7 ms | 0.82 / 3.4 ms | 34.9 | 9.5 MB | — | 128 ms |
| 100 | 1.0 ms | 1.8 / 8.6 ms | 26.7 | 9.5 MB | 2,482 | 45 ms |
| 500 | 2.1 ms | 5.1 / 14.1 ms | 16.3 | 13.6 MB | 10,189 | 82 ms |
| 1000 | 1.0 ms | 5.0 / 22.2 ms | 22.1 | 37.8 MB | 18,569 | 78 ms |

* "First snapshot render" is the time to build the markers of the first snapshot. Clustering keeps it small at
  every size. The delta cost grows with the number of moving markers.
* Above 150 markers below zoom 12, labels are hidden (KNOWN_ISSUES.md), which keeps the DOM bounded.
* One marker per station was verified in every scenario, including 1000.
* The frame rate is from `requestAnimationFrame` over a few seconds in a headless browser with software
  rendering. It is a lower bound, not a measure of smoothness on a real desktop.

## 5. Raspberry Pi 5 and other machines

Nothing was measured on a Pi; x86 figures do not transfer (different CPU, storage on SD or NVMe, different
browser). On the Pi, run:

```bash
cd station_map && ./start_map.sh check
```

```bash
python tools/station_map/perf_run.py --scenario hundred --minutes 30 --sample-every 10 --out pi-hundred.json
```

```bash
python tools/station_map/perf_run.py --scenario five-hundred --minutes 5 --out pi-500.json
```

```bash
python tools/station_map/bench_ingest.py --events 20000
```

Then compare the outputs with the tables above. For the page, open it in the Pi's Chromium and read
Settings → Diagnostics, or run `ui_check.js` if Node and Playwright are installed. Things to watch on a Pi: the
SQLite write latency on an SD card (prefer NVMe or USB SSD for the data folder), and browser frame rate with
500 markers.

## 6. Reproduce

```bash
python -m pytest tests/station_map -q
```

All the commands above leave nothing behind except the `--out` file (`perf_run.py` deletes its temporary data
folder unless `--keep` is given).
