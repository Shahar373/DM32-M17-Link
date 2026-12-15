# Phase 16.2G: Raspberry Pi 5 readiness

**Nothing in this document was run on a Raspberry Pi.** It is a review of what a Pi 5 deployment needs, the tools
prepared for the operator, and what the HOST runs predict. Label of every number here: HOST (x86-64 container) or
GitHub ARM64 runner (`apps-arm64`, an ARM64 VM, not a Pi).

## Review

| Area | Finding | State |
|---|---|---|
| Python | Raspberry Pi OS (Bookworm) ships 3.11; the apps require `>=3.11`; CI runs 3.11 and 3.12 and an ARM64 runner | ready (CI) |
| Wheels | FastAPI, uvicorn, pydantic-core, websockets, numpy have aarch64 wheels; no compiler needed except libm17link (CMake, part of the installers) | ready (ARM64 CI) |
| systemd units | Home Station, receiver, backup and Gateway units are hardened (no capabilities, `ProtectSystem=strict`, private tmp, address families limited); `tests/tools/test_systemd_units.py` checks every unit statically | ready; backup unit fixed in 16.2 |
| Station Map service | there was no unit | example unit `station_map/deploy/m17link-station-map.service` (not installed by any script yet) |
| Resource limits | Home Station: `MemoryHigh=200M`, `MemoryMax=300M`, `TasksMax=64`; Gateway: **none** | Gateway limits left unset until P1 gives Pi numbers (HOST RSS ≈ 70 MB) |
| Device lock | receiver and Home Station share `/run/m17link` (tmpfiles); Gateway defaults to `<state>/run` | a radio shared by the Gateway and another tool on the same Pi needs `[radio] lock_dir = /run/m17link` and group access (HARDWARE_CHECKLIST P7) |
| SD card wear | Home Station health samples ≥ 5 s (enforced), WAL, retention bounded | ready |
| Thermal | not measurable here | P8 |
| Time | units order after `time-sync.target` (Home Station); timestamps never guessed (map) | ready |
| Receive-only | defaults unchanged; the Gateway never transmits without the operator's authorization | ready |

## Offline simulated deployment mode

`tools/phase16_2/pi_validation.py run --simulated` runs the Gateway, Station Map and Home Station demos on loopback
ports 18017/18417/18020, with data in `<out>/sim-data`, no installation, no network, no hardware. On a Pi this gives
"SIMULATION (on a Raspberry Pi)" numbers: the same code paths as production except the radio, the SDR and Telegram.

## The 24-hour validation runner

`tools/phase16_2/pi_validation.py` (Linux, Python standard library only, so it runs on a bare Raspberry Pi OS):

| Requirement | How |
|---|---|
| Snapshots | one JSON line per interval in `snapshots.jsonl`, flushed and fsynced |
| CPU, RSS, peak, fds, threads | `/proc/<pid>/stat`, `status` (VmRSS, VmHWM, Threads), `fd/` per process |
| DB sizes | database and `-wal` sizes, growth per hour |
| Queues / health | health endpoint latency and answer; queue/backlog fields when the endpoint gives them |
| Errors | new `err` lines from journald per unit (attach) or `ERROR`/`Traceback` lines in demo logs (simulated) |
| Disk, thermal | free space, `thermal_zone0`, `vcgencmd get_throttled` |
| Summary | `summary.json` + `summary.md`, also for an unfinished run; RSS floor per hour for leak vs cache |
| Clean shutdown | Ctrl+C / SIGTERM: stops its own demos, writes state and summary |
| Recovery from interrupted monitoring | `state.json` keeps the planned end; the same command continues; gaps are reported, never filled; PID changes across a gap are counted apart from restarts |
| Honest label | HARDWARE only on a Pi with `--attach`; otherwise "SIMULATION (on a Raspberry Pi)" or "HOST (not a Raspberry Pi)" |

Tested on HOST: `tests/tools/test_pi_validation.py` (a simulated run interrupted with SIGINT, resumed after a gap,
summarised; no demo left running; a finished run is not overwritten without `--new`).

The Phase 16 script `tools/phase16/pi_endurance_24h.sh` stays; it drives the older endurance harness and has no
resume.

## Predictions from HOST (to be checked on the Pi)

From the 120-minute runs (ENDURANCE.md): RSS per service 50–77 MB on x86-64 (the Gateway's floor still rising slowly after 2 h, N14); the Pi 5 (4 or 8 GB) has ample memory.
CPU on the Pi 5 is roughly 2–3× slower per core than this host for Python; at the endurance workload (10 reports/s,
100 stations) the Gateway demo used about 14.5 % of one host core on average (17 % max), so a Pi 5 core should stay well below half load.
These are estimates, not measurements.
