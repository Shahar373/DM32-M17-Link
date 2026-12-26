<!-- SPDX-License-Identifier: MIT -->
# Vehicle host resources

**No Raspberry Pi measurement exists.** The numbers below are from a 4-vCPU x86_64 cloud container and only show
relative cost ([bench/host-10k.json](bench/host-10k.json), [bench/host-50k.json](bench/host-50k.json)).

| Item (HOST x86_64, 4 vCPU Xeon 2.30 GHz) | 10 000 records | 50 000 records |
|---|---|---|
| Ingest, one record at a time (the live recorder) | 4902/s | 3745/s |
| Database | 11 MB | 49 MB |
| Summary / map / events view | 0.3–0.5 s | 1.5–2.0 s |
| Printable report | 0.6 s | 3.9 s |
| Peak memory of the benchmark process | 115 MB | 285 MB |
| A page view while polling, p50 / p95 / p99 | 348 / 456 / 503 ms | 1825 / 2455 / 2484 ms |
| Experiment list asked meanwhile, p50 / p95 / p99 | 13 / 135 / 151 ms | 166 / 246 / 307 ms |
| Request errors | 0 | 0 |

Polling workload (`lab_bench.py`): uvicorn on 127.0.0.1 for 60 s; one client asks for summary, map and events of the
whole experiment every 3 s, a second asks for the experiment list every 0.1 s.

Offline tiles: 5 000 reads in under 0.1 s (cached file). SDR: the synthetic source only; RSP1B throughput is in
[PI5_STAGE_A](../../../sdr/docs/PI5_STAGE_A.md) for the receiver, not for this provider. Browser rendering time was
not measured on a phone.

## Limits that protect the gateway

| Limit | Value | When reached |
|---|---|---|
| records per experiment | 100 000 | further records refused |
| lab database data | 256 MB | recording stops (`storage_full`) |
| free disk kept | 512 MB | recording stops |
| records one view reads | newest 50 000 | the report says so |
| recorder errors in a row | 5 | recording stops (`errors`) |

The lab has its own database file, so a full or damaged lab database does not stop the gateway: a damaged one leaves
the module unmounted (checked with S4's loader). Nothing is deleted automatically. `POST /api/v1/lab/retention` with
`older_than_days` is a dry run; `apply: true` removes **ended** experiments only. IQ recording is a separate,
size-limited command (`m17link_sdr.provider`), 7.2 GB per hour at 250 kS/s: use USB storage.

## Procedure on the Pi 5 (owner, later)

On a copy of the repository on the Pi, with the gateway stopped first and then running. No radio is needed.

```bash
python3 tools/station_map/lab_bench.py --records 10000 --json pi-10k.json
```

```bash
python3 tools/station_map/lab_bench.py --records 50000 --json pi-50k.json
```

With the gateway running and a recording on for two hours, sample every minute:

```bash
ps -o rss=,pcpu= -p "$(pgrep -f m17link_vgw | head -1)"
```

```bash
du -b <data_dir>/lab.sqlite3*; df -B1 <data_dir>
```

Record the Pi model, storage type (SD or SSD), temperature and `vcgencmd get_throttled`. With the RSP1B, repeat with
the receiver running and note dropped samples.
