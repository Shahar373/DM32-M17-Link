# Home station performance run

Machine: `{"machine": "x86_64", "python": "3.12.3", "cpus": 4, "mem_mb": {"MemTotal": 16087, "MemAvailable": 15593}, "pi_model": null, "kernel": "6.18.44-fc-v1607", "note": "measured in this environment; not a Raspberry Pi unless pi_model says so"}`

Started 2026-12-14T20:47:52Z, 446 s.

## startup
```json
{
 "api_ready_s": 0.54,
 "first_message_ingested_s": 1.29,
 "rss_mb_after_first_message": {
  "station": 53.0,
  "worker": 86.9
 }
}
```

## steady
```json
{
 "seconds": 60,
 "station": {
  "start_mb": 52.82,
  "end_mb": 53.41,
  "max_mb": 53.41,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 52.82,
  "first_quarter_median_mb": 53.14,
  "last_quarter_median_mb": 53.38,
  "slope_mb_per_h_after_warmup": 22.525,
  "threads_end": 8,
  "threads_max": 8,
  "fds_end": 10,
  "fds_max": 10,
  "cpu_pct_avg": 0.3
 },
 "worker": {
  "start_mb": 86.92,
  "end_mb": 149.11,
  "max_mb": 149.11,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 86.92,
  "first_quarter_median_mb": 86.92,
  "last_quarter_median_mb": 146.43,
  "slope_mb_per_h_after_warmup": 2075.642,
  "threads_end": 6,
  "threads_max": 6,
  "fds_end": 6,
  "fds_max": 6,
  "cpu_pct_avg": 3.0
 },
 "messages_start": 0,
 "messages_end": 52,
 "api": null,
 "ws": null
}
```

## api
```json
{
 "seconds": 60,
 "station": {
  "start_mb": 52.8,
  "end_mb": 55.6,
  "max_mb": 55.6,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 52.8,
  "first_quarter_median_mb": 54.88,
  "last_quarter_median_mb": 55.55,
  "slope_mb_per_h_after_warmup": 74.759,
  "threads_end": 11,
  "threads_max": 11,
  "fds_end": 10,
  "fds_max": 15,
  "cpu_pct_avg": 16.1
 },
 "worker": {
  "start_mb": 86.89,
  "end_mb": 150.88,
  "max_mb": 150.88,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 86.89,
  "first_quarter_median_mb": 86.89,
  "last_quarter_median_mb": 136.91,
  "slope_mb_per_h_after_warmup": 1900.576,
  "threads_end": 6,
  "threads_max": 6,
  "fds_end": 6,
  "fds_max": 6,
  "cpu_pct_avg": 2.8
 },
 "messages_start": 0,
 "messages_end": 52,
 "api": {
  "requests": 2996,
  "errors": 0,
  "all": {
   "n": 2996,
   "p50_ms": 8.7,
   "p95_ms": 13.8,
   "p99_ms": 17.5,
   "max_ms": 43.0
  },
  "by_path": {
   "/api/v1/conversations": {
    "n": 374,
    "p50_ms": 7.0,
    "p95_ms": 10.8,
    "p99_ms": 14.0,
    "max_ms": 35.2
   },
   "/api/v1/events": {
    "n": 374,
    "p50_ms": 7.2,
    "p95_ms": 10.4,
    "p99_ms": 14.9,
    "max_ms": 33.7
   },
   "/api/v1/messages": {
    "n": 375,
    "p50_ms": 9.5,
    "p95_ms": 14.7,
    "p99_ms": 17.5,
    "max_ms": 43.0
   },
   "/api/v1/overview": {
    "n": 375,
    "p50_ms": 11.8,
    "p95_ms": 15.3,
    "p99_ms": 18.4,
    "max_ms": 41.6
   },
   "/api/v1/receiver": {
    "n": 375,
    "p50_ms": 8.9,
    "p95_ms": 12.5,
    "p99_ms": 16.8,
    "max_ms": 39.4
   },
   "/api/v1/stations": {
    "n": 375,
    "p50_ms": 7.0,
    "p95_ms": 10.9,
    "p99_ms": 16.1,
    "max_ms": 41.2
   },
   "/api/v1/system": {
    "n": 374,
    "p50_ms": 10.4,
    "p95_ms": 14.4,
    "p99_ms": 18.3,
    "max_ms": 31.1
   },
   "/api/v1/telegram": {
    "n": 374,
    "p50_ms": 8.6,
    "p95_ms": 11.7,
    "p99_ms": 14.6,
    "max_ms": 30.1
   }
  }
 },
 "ws": null
}
```

## ws
```json
{
 "seconds": 60,
 "station": {
  "start_mb": 52.73,
  "end_mb": 58.2,
  "max_mb": 58.2,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 52.73,
  "first_quarter_median_mb": 55.62,
  "last_quarter_median_mb": 58.18,
  "slope_mb_per_h_after_warmup": 213.373,
  "threads_end": 8,
  "threads_max": 8,
  "fds_end": 30,
  "fds_max": 31,
  "cpu_pct_avg": 2.9
 },
 "worker": {
  "start_mb": 87.0,
  "end_mb": 150.63,
  "max_mb": 150.63,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 87.0,
  "first_quarter_median_mb": 87.07,
  "last_quarter_median_mb": 138.69,
  "slope_mb_per_h_after_warmup": 1595.705,
  "threads_end": 6,
  "threads_max": 6,
  "fds_end": 6,
  "fds_max": 6,
  "cpu_pct_avg": 2.9
 },
 "messages_start": 0,
 "messages_end": 52,
 "api": {
  "requests": 300,
  "errors": 0,
  "all": {
   "n": 300,
   "p50_ms": 3.8,
   "p95_ms": 5.7,
   "p99_ms": 6.5,
   "max_ms": 41.7
  },
  "by_path": {
   "/api/v1/conversations": {
    "n": 37,
    "p50_ms": 3.1,
    "p95_ms": 3.8,
    "p99_ms": 4.0,
    "max_ms": 4.0
   },
   "/api/v1/events": {
    "n": 37,
    "p50_ms": 3.9,
    "p95_ms": 5.1,
    "p99_ms": 41.7,
    "max_ms": 41.7
   },
   "/api/v1/messages": {
    "n": 38,
    "p50_ms": 4.6,
    "p95_ms": 6.1,
    "p99_ms": 6.4,
    "max_ms": 6.4
   },
   "/api/v1/overview": {
    "n": 38,
    "p50_ms": 4.7,
    "p95_ms": 6.5,
    "p99_ms": 32.1,
    "max_ms": 32.1
   },
   "/api/v1/receiver": {
    "n": 38,
    "p50_ms": 3.9,
    "p95_ms": 5.2,
    "p99_ms": 5.8,
    "max_ms": 5.8
   },
   "/api/v1/stations": {
    "n": 38,
    "p50_ms": 3.2,
    "p95_ms": 4.5,
    "p99_ms": 5.8,
    "max_ms": 5.8
   },
   "/api/v1/system": {
    "n": 37,
    "p50_ms": 4.2,
    "p95_ms": 5.7,
    "p99_ms": 5.8,
    "max_ms": 5.8
   },
   "/api/v1/telegram": {
    "n": 37,
    "p50_ms": 3.4,
    "p95_ms": 4.8,
    "p99_ms": 5.7,
    "max_ms": 5.7
   }
  }
 },
 "ws": {
  "clients": 20,
  "slow_clients": 0,
  "connects": 80,
  "events_received": 5500,
  "resyncs": 0,
  "errors": 0
 }
}
```

## slow_ws
```json
{
 "seconds": 60,
 "station": {
  "start_mb": 52.75,
  "end_mb": 55.93,
  "max_mb": 55.93,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 52.75,
  "first_quarter_median_mb": 55.4,
  "last_quarter_median_mb": 55.91,
  "slope_mb_per_h_after_warmup": 70.847,
  "threads_end": 9,
  "threads_max": 9,
  "fds_end": 12,
  "fds_max": 22,
  "cpu_pct_avg": 6.9
 },
 "worker": {
  "start_mb": 86.92,
  "end_mb": 148.28,
  "max_mb": 148.28,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 86.92,
  "first_quarter_median_mb": 86.99,
  "last_quarter_median_mb": 147.58,
  "slope_mb_per_h_after_warmup": 1799.968,
  "threads_end": 6,
  "threads_max": 6,
  "fds_end": 6,
  "fds_max": 6,
  "cpu_pct_avg": 2.9
 },
 "messages_start": 0,
 "messages_end": 52,
 "api": {
  "requests": 1198,
  "errors": 0,
  "all": {
   "n": 1198,
   "p50_ms": 5.1,
   "p95_ms": 9.2,
   "p99_ms": 12.8,
   "max_ms": 42.3
  },
  "by_path": {
   "/api/v1/conversations": {
    "n": 149,
    "p50_ms": 4.2,
    "p95_ms": 6.2,
    "p99_ms": 8.3,
    "max_ms": 9.1
   },
   "/api/v1/events": {
    "n": 149,
    "p50_ms": 4.7,
    "p95_ms": 7.0,
    "p99_ms": 8.1,
    "max_ms": 12.6
   },
   "/api/v1/messages": {
    "n": 150,
    "p50_ms": 6.4,
    "p95_ms": 10.5,
    "p99_ms": 39.0,
    "max_ms": 42.3
   },
   "/api/v1/overview": {
    "n": 150,
    "p50_ms": 8.0,
    "p95_ms": 12.8,
    "p99_ms": 33.6,
    "max_ms": 40.7
   },
   "/api/v1/receiver": {
    "n": 150,
    "p50_ms": 5.1,
    "p95_ms": 7.0,
    "p99_ms": 7.5,
    "max_ms": 7.6
   },
   "/api/v1/stations": {
    "n": 150,
    "p50_ms": 4.3,
    "p95_ms": 5.8,
    "p99_ms": 6.6,
    "max_ms": 7.8
   },
   "/api/v1/system": {
    "n": 150,
    "p50_ms": 5.9,
    "p95_ms": 7.5,
    "p99_ms": 11.0,
    "max_ms": 11.5
   },
   "/api/v1/telegram": {
    "n": 150,
    "p50_ms": 4.6,
    "p95_ms": 5.8,
    "p99_ms": 8.6,
    "max_ms": 9.8
   }
  }
 },
 "ws": {
  "clients": 2,
  "slow_clients": 10,
  "connects": 12,
  "events_received": 560,
  "resyncs": 0,
  "errors": 0
 }
}
```

## burst
```json
{
 "messages": 20000,
 "session": "20261214-205201-74a468",
 "all_ingested": true,
 "ingested": 20000,
 "seconds": 11.98,
 "msg_per_s": 1669.3,
 "station": {
  "start_mb": 52.68,
  "end_mb": 62.72,
  "max_mb": 62.72,
  "samples": 29,
  "warmup_s": 0,
  "after_warmup_start_mb": 52.68,
  "first_quarter_median_mb": 52.68,
  "last_quarter_median_mb": 62.21,
  "slope_mb_per_h_after_warmup": 2577.245,
  "threads_end": 8,
  "threads_max": 8,
  "fds_end": 11,
  "fds_max": 11,
  "cpu_pct_avg": 9.1
 },
 "query_after": {
  "/api/v1/messages?limit=50": {
   "n": 3,
   "p50_ms": 5.0,
   "p95_ms": 32.7,
   "p99_ms": 32.7,
   "max_ms": 32.7
  },
  "/api/v1/messages?q=burst%2099&limit=50": {
   "n": 3,
   "p50_ms": 9.9,
   "p95_ms": 11.6,
   "p99_ms": 11.6,
   "max_ms": 11.6
  },
  "/api/v1/conversations": {
   "n": 3,
   "p50_ms": 29.0,
   "p95_ms": 31.2,
   "p99_ms": 31.2,
   "max_ms": 31.2
  },
  "/api/v1/stations": {
   "n": 3,
   "p50_ms": 3.0,
   "p95_ms": 3.8,
   "p99_ms": 3.8,
   "max_ms": 3.8
  },
  "/api/v1/overview": {
   "n": 3,
   "p50_ms": 6.8,
   "p95_ms": 7.1,
   "p99_ms": 7.1,
   "max_ms": 7.1
  }
 }
}
```

## large_db
```json
{
 "messages": 200000,
 "seed_s": 3.3,
 "startup_s": 0.41,
 "db_mb": 80.1,
 "latency": {
  "/api/v1/overview": {
   "n": 5,
   "p50_ms": 2.8,
   "p95_ms": 28.9,
   "p99_ms": 28.9,
   "max_ms": 28.9
  },
  "/api/v1/messages?limit=50": {
   "n": 5,
   "p50_ms": 5.4,
   "p95_ms": 6.4,
   "p99_ms": 6.4,
   "max_ms": 6.4
  },
  "/api/v1/messages?q=SEED%2042&limit=50": {
   "n": 5,
   "p50_ms": 71.7,
   "p95_ms": 74.4,
   "p99_ms": 74.4,
   "max_ms": 74.4
  },
  "/api/v1/messages?q=%D7%A9%D7%9C%D7%95%D7%9D&limit=50": {
   "n": 5,
   "p50_ms": 5.8,
   "p95_ms": 7.1,
   "p99_ms": 7.1,
   "max_ms": 7.1
  },
  "/api/v1/messages?src=N7SEED&limit=50": {
   "n": 5,
   "p50_ms": 5.1,
   "p95_ms": 7.6,
   "p99_ms": 7.6,
   "max_ms": 7.6
  },
  "/api/v1/messages?fwd=filtered&limit=50": {
   "n": 5,
   "p50_ms": 75.6,
   "p95_ms": 77.9,
   "p99_ms": 77.9,
   "max_ms": 77.9
  },
  "/api/v1/conversations": {
   "n": 5,
   "p50_ms": 361.3,
   "p95_ms": 380.7,
   "p99_ms": 380.7,
   "max_ms": 380.7
  },
  "/api/v1/stations": {
   "n": 5,
   "p50_ms": 10.7,
   "p95_ms": 11.4,
   "p99_ms": 11.4,
   "max_ms": 11.4
  },
  "/api/v1/stations?q=N1": {
   "n": 5,
   "p50_ms": 5.2,
   "p95_ms": 5.7,
   "p99_ms": 5.7,
   "max_ms": 5.7
  },
  "/api/v1/system": {
   "n": 5,
   "p50_ms": 4.3,
   "p95_ms": 4.6,
   "p99_ms": 4.6,
   "max_ms": 4.6
  }
 },
 "20_pages_of_200_s": 0.22,
 "backup_s": 4.54,
 "backup_mb": 21.82,
 "station_rss_mb": 57.8,
 "station_hwm_mb": 58.4
}
```

## worker_kill
```json
{
 "kills": [
  {
   "killed_pid": 29206,
   "dashboard_saw_stale_s": 10.1,
   "receiving_again_s": 12.3,
   "new_messages_after": true,
   "station_health": "ok"
  },
  {
   "killed_pid": 29241,
   "dashboard_saw_stale_s": 9.6,
   "receiving_again_s": 11.8,
   "new_messages_after": true,
   "station_health": "ok"
  },
  {
   "killed_pid": 29249,
   "dashboard_saw_stale_s": 9.6,
   "receiving_again_s": 11.8,
   "new_messages_after": true,
   "station_health": "ok"
  }
 ],
 "duplicate_rows": 0,
 "interrupted_session_events": 3
}
```

## telegram_outage
```json
{
 "queue_max": 190,
 "drained": true,
 "counters": {
  "accepted": 197,
  "filtered": 15,
  "queued": 197,
  "api_accepted": 197,
  "retries": 13,
  "uncertain": 0,
  "failed_attempts": 13,
  "queue_full": 0
 },
 "today": {
  "filtered": 15,
  "forwarded": 197
 },
 "station": {
  "start_mb": 53.64,
  "end_mb": 56.06,
  "max_mb": 56.06,
  "samples": 70,
  "warmup_s": 0,
  "after_warmup_start_mb": 53.64,
  "first_quarter_median_mb": 55.45,
  "last_quarter_median_mb": 55.93,
  "slope_mb_per_h_after_warmup": 64.736,
  "threads_end": 10,
  "threads_max": 10,
  "fds_end": 12,
  "fds_max": 12,
  "cpu_pct_avg": 1.1
 },
 "simulated": true
}
```

## profile_b
```json
{
 "station": {
  "start_mb": 55.03,
  "end_mb": 56.56,
  "max_mb": 56.56,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 55.03,
  "first_quarter_median_mb": 55.6,
  "last_quarter_median_mb": 56.43,
  "slope_mb_per_h_after_warmup": 72.549,
  "threads_end": 8,
  "threads_max": 8,
  "fds_end": 10,
  "fds_max": 11,
  "cpu_pct_avg": 1.7
 },
 "gateway": {
  "start_mb": 70.54,
  "end_mb": 72.59,
  "max_mb": 72.59,
  "samples": 30,
  "warmup_s": 0,
  "after_warmup_start_mb": 70.54,
  "first_quarter_median_mb": 70.99,
  "last_quarter_median_mb": 72.41,
  "slope_mb_per_h_after_warmup": 114.9,
  "threads_end": 15,
  "threads_max": 15,
  "fds_end": 10,
  "fds_max": 11,
  "cpu_pct_avg": 10.4
 },
 "messages_ingested": 28,
 "receiver_status": "CONNECTED",
 "api": {
  "requests": 300,
  "errors": 0,
  "all": {
   "n": 300,
   "p50_ms": 3.1,
   "p95_ms": 4.4,
   "p99_ms": 6.2,
   "max_ms": 34.8
  },
  "by_path": {
   "/api/v1/conversations": {
    "n": 37,
    "p50_ms": 2.9,
    "p95_ms": 4.2,
    "p99_ms": 4.4,
    "max_ms": 4.4
   },
   "/api/v1/events": {
    "n": 37,
    "p50_ms": 3.0,
    "p95_ms": 4.5,
    "p99_ms": 34.8,
    "max_ms": 34.8
   },
   "/api/v1/messages": {
    "n": 38,
    "p50_ms": 3.8,
    "p95_ms": 6.2,
    "p99_ms": 6.2,
    "max_ms": 6.2
   },
   "/api/v1/overview": {
    "n": 38,
    "p50_ms": 3.5,
    "p95_ms": 4.8,
    "p99_ms": 27.4,
    "max_ms": 27.4
   },
   "/api/v1/receiver": {
    "n": 38,
    "p50_ms": 3.1,
    "p95_ms": 4.2,
    "p99_ms": 4.2,
    "max_ms": 4.2
   },
   "/api/v1/stations": {
    "n": 38,
    "p50_ms": 2.9,
    "p95_ms": 3.6,
    "p99_ms": 3.7,
    "max_ms": 3.7
   },
   "/api/v1/system": {
    "n": 37,
    "p50_ms": 3.4,
    "p95_ms": 4.4,
    "p99_ms": 4.7,
    "max_ms": 4.7
   },
   "/api/v1/telegram": {
    "n": 37,
    "p50_ms": 2.8,
    "p95_ms": 3.2,
    "p99_ms": 3.4,
    "max_ms": 3.4
   }
  }
 },
 "simulated": true
}
```
