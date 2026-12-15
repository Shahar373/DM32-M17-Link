# Home station performance run

Machine: `{"machine": "x86_64", "python": "3.12.3", "cpus": 4, "mem_mb": {"MemTotal": 16087, "MemAvailable": 15607}, "pi_model": null, "kernel": "6.18.44-fc-v1607", "note": "measured in this environment; not a Raspberry Pi unless pi_model says so"}`

Started 2026-12-14T20:55:21Z, 3602 s.

## soak
```json
{
 "seconds": 3600.0,
 "station": {
  "start_mb": 52.79,
  "end_mb": 60.72,
  "max_mb": 60.72,
  "samples": 361,
  "warmup_s": 600,
  "after_warmup_start_mb": 56.43,
  "first_quarter_median_mb": 57.18,
  "last_quarter_median_mb": 60.53,
  "slope_mb_per_h_after_warmup": 5.382,
  "threads_end": 8,
  "threads_max": 8,
  "fds_end": 14,
  "fds_max": 16,
  "cpu_pct_avg": 1.2
 },
 "worker": {
  "start_mb": 87.09,
  "end_mb": 213.83,
  "max_mb": 272.32,
  "samples": 360,
  "warmup_s": 600,
  "after_warmup_start_mb": 170.46,
  "first_quarter_median_mb": 152.7,
  "last_quarter_median_mb": 179.95,
  "slope_mb_per_h_after_warmup": 13.651,
  "threads_end": 6,
  "threads_max": 6,
  "fds_end": 6,
  "fds_max": 6,
  "cpu_pct_avg": 0.7
 },
 "messages_start": 0,
 "messages_end": 3195,
 "api": {
  "requests": 3600,
  "errors": 0,
  "all": {
   "n": 3600,
   "p50_ms": 4.9,
   "p95_ms": 8.2,
   "p99_ms": 31.1,
   "max_ms": 55.0
  },
  "by_path": {
   "/api/v1/conversations": {
    "n": 450,
    "p50_ms": 4.1,
    "p95_ms": 28.4,
    "p99_ms": 31.8,
    "max_ms": 34.8
   },
   "/api/v1/events": {
    "n": 450,
    "p50_ms": 6.0,
    "p95_ms": 8.2,
    "p99_ms": 9.4,
    "max_ms": 39.2
   },
   "/api/v1/messages": {
    "n": 450,
    "p50_ms": 5.9,
    "p95_ms": 29.8,
    "p99_ms": 33.4,
    "max_ms": 45.9
   },
   "/api/v1/overview": {
    "n": 450,
    "p50_ms": 5.3,
    "p95_ms": 7.2,
    "p99_ms": 10.4,
    "max_ms": 55.0
   },
   "/api/v1/receiver": {
    "n": 450,
    "p50_ms": 4.2,
    "p95_ms": 28.9,
    "p99_ms": 35.3,
    "max_ms": 40.1
   },
   "/api/v1/stations": {
    "n": 450,
    "p50_ms": 3.1,
    "p95_ms": 4.5,
    "p99_ms": 5.2,
    "max_ms": 5.9
   },
   "/api/v1/system": {
    "n": 450,
    "p50_ms": 5.3,
    "p95_ms": 29.1,
    "p99_ms": 32.9,
    "max_ms": 36.1
   },
   "/api/v1/telegram": {
    "n": 450,
    "p50_ms": 4.5,
    "p95_ms": 6.4,
    "p99_ms": 7.9,
    "max_ms": 10.4
   }
  }
 },
 "ws": {
  "clients": 4,
  "slow_clients": 1,
  "connects": 49,
  "events_received": 65404,
  "resyncs": 0,
  "errors": 0
 },
 "worker_kills_at_s": [
  900,
  1801,
  2702
 ],
 "backups": [
  174855,
  345059
 ],
 "duplicate_rows": 0,
 "integrity": "ok",
 "db_mb": 2.62
}
```
