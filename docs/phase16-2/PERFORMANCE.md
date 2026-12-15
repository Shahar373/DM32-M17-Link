# Phase 16.2H: performance investigation

Label: **HOST, SYNTHETIC**. x86-64 container, Python 3.12.3. None of this was measured on a Raspberry Pi or on
Windows. Raw data: [data/home_api_probe_before.json](data/home_api_probe_before.json),
[data/home_api_probe_after.json](data/home_api_probe_after.json); endurance and scale data: see ENDURANCE.md.

## Method

`tools/phase16_2/home_api_probe.py` seeds a Home Station database with 0, 10 000 and 100 000 synthetic messages
(300 stations), then times every read endpoint in-process through the ASGI app (no network, so these numbers show
server work, not loopback cost), 200 requests each, and also times the underlying store calls directly. "Before" is
`4f93987`; "after" is commit `62e3fde`.

## Findings

1. **`/conversations` grew linearly with the table.** At 100 000 messages it took 193 ms p50. The query joined
   `stations` on every message before grouping. Rewritten to aggregate per source first and join the small result
   (`station.py`), with a covering index `messages_src_fwd (src, received_at, fwd_state)`. The index is created with
   `CREATE INDEX IF NOT EXISTS` after migrations, so the schema version is unchanged and old databases gain it on start.
2. **Response serialisation was a large fixed cost.** FastAPI validated and re-encoded already-plain dicts through
   `jsonable_encoder`. Read endpoints now return `JSONResponse` directly (`_json()`), which cut 2–4 ms per list call.
3. **`COUNT(*)` is not a cost** (0.01 ms at 100 000 rows); it was suspected and ruled out.
4. **Token checks are free** (constant-time compare, under 0.01 ms).
5. **Health is dominated by `statvfs` and a sample query**, about 0.4 ms. Not worth changing.

### p50 / p95 in ms (in-process)

| Endpoint | 10 000 before | 10 000 after | 100 000 before | 100 000 after |
|---|---|---|---|---|
| `/messages?limit=50` | 9.55 / 11.63 | 5.42 / 7.65 | 8.92 / 10.97 | 6.36 / 7.86 |
| `/messages?q=CQ` | 9.05 / 11.54 | 6.10 / 8.30 | 9.82 / 12.17 | 7.37 / 10.19 |
| `/messages?src=STN42` | 8.33 / 10.50 | 5.63 / 7.78 | 9.14 / 11.37 | 6.84 / 8.60 |
| `/conversations` | 27.62 / 33.03 | 11.40 / 15.65 | **192.95 / 225.54** | **52.61 / 65.14** |
| `/stations` | 17.33 / 22.54 | 8.93 / 11.90 | 14.64 / 19.69 | 9.31 / 12.33 |
| `/overview` | 6.49 / 8.15 | 5.77 / 8.21 | 6.78 / 8.73 | 6.56 / 8.61 |
| `/health` | 5.80 / 8.92 | 5.54 / 6.75 | 5.37 / 6.81 | 5.55 / 7.20 |

The empty-database rows hardly change (3.4–5.7 ms); that is the framework floor. `/conversations` still grows
with the table (52 ms at 100 000) because it scans every message once; a summary table would remove that, but it
changes the schema and was left for later (follow-up of N8 in KNOWN_ISSUES_REVIEW).

## Twelve questions from the task

| # | Question | Answer | How |
|---|---|---|---|
| 1 | Memory leak or cache growth? | Cache / allocator growth that flattens. The RSS floor per hour (the minimum RSS seen in each hour) stops rising after the first hour | ENDURANCE.md, `pi_validation` summary |
| 2 | File descriptors | Stable per service over 120 min (no growth after warm-up) | endurance `processes.*.fds` |
| 3 | Threads | Stable; uvicorn worker pool plus one notifier thread | endurance `processes.*.threads` |
| 4 | WebSocket clients | Map and Home WebSockets reconnect after every restart; no lost clients left registered (count returns to the connected number) | endurance `map_ws`, `home_ws` |
| 5 | SQLite connection lifetime | One connection per request in Station Map and Home Station, closed in `finally`; Gateway keeps one per worker. Station Map now also closes on `DatabaseError` (a Windows rename fix) | code review + Windows CI |
| 6 | WAL growth | WAL resets at checkpoints; it never exceeded a few MB in 120 min | endurance DB sizes |
| 7 | Database growth | Linear with ingest and bounded by retention (history 7 days default in the map, messages by count/age in Home) | DATABASE_AND_RETENTION.md |
| 8 | Query latency at scale | See the table above | probe |
| 9 | Event rate limits | Map ingest is bounded by its per-station rate limiter; Home health sampling at ≥ 5 s | code |
| 10 | Startup time | Each service answers its liveness endpoint in 1–2 s on HOST; Studio waits up to 20 s | `test_studio_services` |
| 11 | Shutdown | Studio `terminate()` then `kill()` after 5 s; every service in the endurance runs exited on SIGTERM in < 2 s | endurance restarts |
| 12 | CPU | Gateway demo highest (sim world); all three together below one core at 10 events/s | endurance `processes.*.cpu` |

Items 1–4, 6, 11 and 12 rest on the endurance runs; see ENDURANCE.md for the actual figures and their CPU
contention caveat.
