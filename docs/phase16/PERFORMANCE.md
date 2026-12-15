# Phase 16H: performance

**Machine for every number on this page:** x86-64 development container, 4 CPUs, Linux 6.18, Python 3.13. These are
**not Raspberry Pi numbers**; a Pi 4/5 is expected to be several times slower per core. Pi measurements:
[HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md) §C. Data is synthetic. Endurance (60 min, all three apps together):
[ENDURANCE.md](ENDURANCE.md).

## 1. Scale: 1 … 1000 stations

`python tools/phase16/scale_run.py --out docs/phase16/data/perf` ([scale.json](data/perf/scale.json)).
Each station sends 20 location reports (VD v1 bodies). Path: SDK decode → `m17link.location.v1` → Station Map engine
→ Home Station store, then the Station Directory query. Then 500 (or all, if fewer) reports are sent again to test
duplicate suppression.

| Stations | Reports | Decode /s | Map ingest /s | Home ingest /s | Repeats sent | Repeats stored (map / home) | Directory query | Map DB | Home DB | Peak RSS |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 20 | 110,266 | 18,084 | 31,587 | 20 | 0 / 0 | 0.08 ms | 60 KB | 140 KB | 21.4 MB |
| 10 | 200 | 209,020 | 18,161 | 55,052 | 200 | 0 / 0 | 0.16 ms | 116 KB | 284 KB | 22.5 MB |
| 50 | 1,000 | 255,991 | 23,524 | 55,272 | 500 | 0 / 0 | 0.34 ms | 312 KB | 944 KB | 25.5 MB |
| 100 | 2,000 | 266,504 | 20,816 | 50,625 | 500 | 0 / 0 | 0.62 ms | 564 KB | 1.7 MB | 28.8 MB |
| 500 | 10,000 | 243,786 | 15,276 | 34,436 | 500 | 0 / 0 | 2.66 ms | 2.5 MB | 8.1 MB | 46.7 MB |
| 1000 | 20,000 | 245,990 | 13,997 | 30,643 | 500 | 0 / 0 | 7.7 ms | 5.0 MB | 16.0 MB | 69.4 MB |

- Duplicate suppression: every repeat was flagged by the map and none was stored twice, at every scale.
- Every station count on the map equals the number of stations sent.
- Map throughput falls by about a third from 100 to 1000 stations (20.8k → 14.0k /s): per-station state and indexes grow. The
  Directory query grows roughly linearly (7.7 ms at 1000); fine for a dashboard refresh.
- Dropped messages: 0. API errors: 0 (in-process; HTTP errors are in the endurance run).

## 2. Memory growth: leak, allocator, cache or database?

`python tools/phase16/mem_growth.py --rounds 160 --stations 200 --out docs/phase16/data/perf`
([mem_growth.json](data/perf/mem_growth.json)). Each round ingests 200 location reports (and, for the Home Station,
200 messages). After every round: RSS, RSS after `malloc_trim(0)` (the difference is memory the allocator kept),
the live Python heap (`tracemalloc`), cache sizes and database size. Growth per round is taken over the last quarter.

| Component / workload | Python heap start → end | Heap growth per round (last quarter) | Allocator retained | Database at end | Classification |
|---|---|---|---|---|---|
| Station Map, **same 200 stations** every round | 3.2 → 9.7 MB | +1.1 KB (flat) | 0.1 MB | 11.8 MB | **bounded cache**: the dedupe cache grows by 200 keys per round until its cap (`SEEN_MEMORY_MAX` = 20,000) at round 100, then stops; history in the DB is pruned by retention |
| Station Map, **200 new stations** every round (32,000 at the end) | 3.4 → 45.6 MB | +216 KB | 0.2 MB | 43.3 MB | **intentional, per distinct station**: about 1.4 KB of memory per station ever seen. Stations are not evicted by age, only deleted, merged or cleared by the operator. 1,000 stations ≈ 1.4 MB |
| Home Station, same 200 stations | 3.8 → 4.0 MB | +0.7 KB (flat) | 0.3 MB | 43.8 MB | **database growth only** (messages and positions are kept until retention); memory flat |
| Home Station, 200 new stations every round | 3.9 → 4.0 MB | +0.7 KB (flat) | 0.3 MB | 50.1 MB | same: per-station data lives in SQLite, not in memory |

Findings:

- **No leak found.** With a station set that does not grow, live memory is flat once the bounded caches fill.
- **Allocator retention is small** (0.1–0.3 MB that `malloc_trim` returns).
- **Simulation allocations**: the synthetic event lists are built per round and freed; they do not show in the
  end-of-round heap.
- The Home Station's RSS in this probe includes what the earlier Station Map runs left in the same process; use the
  heap column for it. Its per-process RSS is measured in the endurance run.
- Risk to note (K18): the Station Map keeps every station ever seen in memory. On a busy shared channel over months
  this grows slowly (1.4 KB per distinct station); an age-based eviction could be added later if needed.

## 3. WebSocket latency and the 60-minute run

Gateway dashboard WebSocket (x86, loopback, 400 messages, [ws_latency.json](data/perf/ws_latency.json)):
- REST round trip: p50 5.1 ms, p95 7.5 ms.
- REST → `message.queued` event: p50 4.3 ms, p95 6.8 ms, max 23.5 ms.
- 0 errors.

The API's per-token limit (240/min) answered HTTP 429 to an unpaced run, as designed.

Per-process RSS, CPU, file descriptors, API latency and database growth over 60 minutes with all three applications:
[ENDURANCE.md](ENDURANCE.md). In short: 0 errors, no restart, RSS flattening, no leak signature.

## 4. What was not measured here

Not measured here:
- CPU per message on a Pi;
- WebSocket latency on a Pi;
- SD-card write rates;
- thermal behaviour.

See the 24 h Pi script `tools/phase16/pi_endurance_24h.sh` (NOT VERIFIED, K15).
