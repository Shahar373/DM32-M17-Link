# Home station performance run

Machine: `{"machine": "x86_64", "python": "3.12.3", "cpus": 4, "mem_mb": {"MemTotal": 16087, "MemAvailable": 15662}, "pi_model": null, "kernel": "6.18.44-fc-v1607", "note": "measured in this environment; not a Raspberry Pi unless pi_model says so"}`

Started 2026-12-14T19:41:10Z, 3602 s.

## soak
```json
{
 "seconds": 3600.0,
 "station": {
  "start_mb": 52.59,
  "end_mb": 60.07,
  "max_mb": 60.86,
  "samples": 361,
  "warmup_s": 600,
  "after_warmup_start_mb": 56.2,
  "first_quarter_median_mb": 56.96,
  "last_quarter_median_mb": 59.99,
  "slope_mb_per_h_after_warmup": 4.817,
  "threads_end": 8,
  "threads_max": 8,
  "fds_end": 14,
  "fds_max": 16,
  "cpu_pct_avg": 1.1
 },
 "worker": {
  "start_mb": 86.74,
  "end_mb": 261.85,
  "max_mb": 297.27,
  "samples": 360,
  "warmup_s": 600,
  "after_warmup_start_mb": 150.8,
  "first_quarter_median_mb": 222.18,
  "last_quarter_median_mb": 248.81,
  "slope_mb_per_h_after_warmup": 30.957,
  "threads_end": 6,
  "threads_max": 6,
  "fds_end": 6,
  "fds_max": 6,
  "cpu_pct_avg": 0.7
 },
 "messages_start": 0,
 "messages_end": 3197,
 "api": {
  "requests": 3600,
  "errors": 0,
  "all": {
   "n": 3600,
   "p50_ms": 4.8,
   "p95_ms": 8.2,
   "p99_ms": 31.3,
   "max_ms": 48.4
  },
  "by_path": {
   "/api/v1/conversations": {
    "n": 450,
    "p50_ms": 4.1,
    "p95_ms": 5.9,
    "p99_ms": 6.8,
    "max_ms": 10.5
   },
   "/api/v1/events": {
    "n": 450,
    "p50_ms": 6.2,
    "p95_ms": 30.3,
    "p99_ms": 33.8,
    "max_ms": 48.4
   },
   "/api/v1/messages": {
    "n": 450,
    "p50_ms": 5.7,
    "p95_ms": 7.7,
    "p99_ms": 9.4,
    "max_ms": 14.4
   },
   "/api/v1/overview": {
    "n": 450,
    "p50_ms": 5.0,
    "p95_ms": 29.5,
    "p99_ms": 32.3,
    "max_ms": 38.8
   },
   "/api/v1/receiver": {
    "n": 450,
    "p50_ms": 4.1,
    "p95_ms": 5.8,
    "p99_ms": 7.3,
    "max_ms": 9.5
   },
   "/api/v1/stations": {
    "n": 450,
    "p50_ms": 3.2,
    "p95_ms": 27.6,
    "p99_ms": 32.6,
    "max_ms": 43.0
   },
   "/api/v1/system": {
    "n": 450,
    "p50_ms": 4.8,
    "p95_ms": 6.8,
    "p99_ms": 8.4,
    "max_ms": 10.1
   },
   "/api/v1/telegram": {
    "n": 450,
    "p50_ms": 4.7,
    "p95_ms": 28.7,
    "p99_ms": 37.5,
    "max_ms": 45.6
   }
  }
 },
 "ws": {
  "clients": 4,
  "slow_clients": 1,
  "connects": 49,
  "events_received": 65420,
  "resyncs": 0,
  "errors": 0
 },
 "worker_kills_at_s": [
  900,
  1801,
  2702
 ],
 "backups": [
  174745,
  343830
 ],
 "duplicate_rows": 0,
 "integrity": "ok",
 "db_mb": 2.63
}
```
