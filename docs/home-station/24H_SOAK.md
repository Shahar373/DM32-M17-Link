# The 24-hour soak (for the operator, on the Pi)

In this phase a 60-minute soak was run on x86-64 (PERFORMANCE.md). **A 24-hour run, and any run on a Raspberry Pi,
is still to be done.** This page says how to run it and what to send back.

`tools/home_station/soak_24h.sh` has two modes. Neither touches the radio, transmits, or contacts Telegram.

## Mode 1: `--synthetic` (before going live)

```bash
nohup tools/home_station/soak_24h.sh --synthetic --hours 24 --out ~/soak-synthetic > ~/soak-synthetic.log 2>&1 &
```

This runs a separate, temporary home station (its own directories and port) with the real receiver worker. The
worker is fed by the SYNTHETIC IQ source (no SDR is opened) and the offline mock Telegram, under mixed load:

* the dashboard API is polled continuously, with several WebSocket clients, one of them deliberately slow;
* the receiver worker is killed (SIGKILL) every 15 minutes and restarted, to check exactly-once ingest and the
  `interrupted` marking;
* a backup is taken every 20 minutes (and verified);
* process memory, threads, file descriptors and CPU are sampled every 10 s.

It reads `perf.py soak` from the checkout (`--hours` × 60 minutes) and writes `perf.json` and `perf.md`. For the most
representative numbers, stop the installed services first so the soak has the CPU to itself:

```bash
sudo systemctl stop m17link-home m17link-home-receiver
```

## Mode 2: `--installed` (the real thing)

```bash
nohup tools/home_station/soak_24h.sh --installed --hours 24 --out ~/soak-installed > ~/soak-installed.log 2>&1 &
```

This observes the installed services **read-only** as they run with the real receiver. Every 60 s it records the
memory (RSS), threads and open files of `m17link-home`, `m17link-home-receiver` (and `m17link-gateway` if present),
their systemd restart counters, the CPU temperature and throttling flags, the disk usage, and whether
`/api/v1/livez` answers. It changes nothing. Output: `soak.csv` and `summary.txt`.

Short trial runs: `--seconds 300 --interval 10`.

## How to read the result

`summary.txt` gives, per service:

* the RSS at the start, the end and the maximum;
* the **trend after a 1-hour warm-up**, in MB per hour. Python processes grow in their first hour (allocator arenas,
  SQLite cache, imports), so the trend before warm-up says nothing. A trend near 0 after warm-up is healthy. A
  steady positive trend across the whole day (for example more than 1 MB/h) is worth reporting, together with the
  CSV;
* the systemd restart counter at the start and the end, and how many different PIDs were seen. Any unexpected
  restart is worth reporting;
* how many `/api/v1/livez` checks failed, and the median answer time.

`soak.csv` has the rest, one row per service per minute: threads and open files (these should stay flat), the CPU
temperature, the throttling flags and disk usage.

No memory leak is claimed fixed or absent without such a measurement after warm-up.

## What to send back

`summary.txt`, `soak.csv` (or `perf.json` / `perf.md`), and the redacted diagnostics bundle:

```bash
sudo /opt/m17link-home/bin/diagnostics.sh
```

Also send the Pi model and OS (`cat /proc/device-tree/model; cat /etc/os-release`), the power supply, and the
storage type (SD or SSD).
