# Endurance run of the vehicle gateway (HOST measurement)

**Label: HOST.** These numbers come from a development container, **not** from a Raspberry Pi.
A Pi 5 has a different CPU, memory and storage. PI-5 in the hardware validation matrix is the Pi run.

**Generated** from `endurance-host-30min.json` by `gateway/tests/endurance/report_md.py`. Nothing in
this page was typed by hand. The raw samples are in the JSON file.

| Item | Value |
|---|---|
| Machine | Linux-6.18.44-fc-v2771-x86_64-with-glibc2.39, 4 CPUs, Python 3.13.18 |
| Started | 2026-12-17T13:26:29 UTC |
| Wall time | 1802.6 s (30.0 min requested) |
| Simulation time scale | 10.0× (simulated stations talk and move 10.0× faster) |
| Outgoing text rate | one message every 5.0 s through the REST API |
| Gateway start to healthy | 0.63 s |

## Resources

| Metric | Value |
|---|---|
| Process RSS (MB): first sample / max / last | 67.7 / 79.9 / 79.9 |
| CPU time before the crash | 11.28 s over 900.1 s wall (1.3 % of one core) |
| CPU after the restart (% of one core) | 1.6 |
| Database incl. WAL (MB): first sample / last | 0.338 / 5.849 |
| Incoming messages stored / positions stored | 224 / 3834 |

## Latency and throughput

| Metric | Value |
|---|---|
| WebSocket events received | 16733 |
| Event latency, publish to client (ms): median / p95 / p99 / max | 1.9 / 6.39 / 9.48 / 25.22 |
| WebSocket sequence gaps (missed events) | 0 |
| WebSocket reconnects (includes the planned crash) | 3 |
| Messages sent through the API | 360 |
| POST → TRANSMITTED (s): n / median / p95 / max | 234 / 0.022 / 256.056 / 303.81 |
| POST → ACKNOWLEDGED (s): n / median / p95 | 201 / 0.454 / 256.287 |
| Outgoing states at the end | ACKNOWLEDGED 206, QUEUED 125, TRANSMITTED 34 |
| Events by type | log 7, message.new 588, message.state 1049, position.new 3829, radio.rx 5382, radio.state 478, radio.tx 478, station.update 4138, status 520, system.metrics 179, voice.new 85 |

## Crash recovery (SIGKILL halfway, with messages queued)

| Check | Result |
|---|---|
| Restart to healthy | 0.72 s |
| Messages queued just before the kill | 5 |
| Their states after the restart | QUEUED/held 5 |
| Sent automatically after the restart | **0** (must be 0) |
| Alerts after the restart | unclean_stop, held, battery, battery, battery |

## How to read these numbers

- **The queue grows by design.** The runner posts 720 messages per hour (one every 5 s), and the simulated stations add their own traffic. The TX budget (`radio.max_tx_per_hour`, default 120, counted in real time and not scaled) stops the scheduler once 120 transmissions were made in the last hour. Messages then wait in QUEUED (the head of the queue shows `waiting: budget`) instead of being sent. This is what drives the high p95/max of POST → TRANSMITTED and the QUEUED count at the end. The median shows the latency while the budget had room.
- **TRANSMITTED without ACKNOWLEDGED** are transmissions whose simulated ACK did not arrive (`simulation.ack_probability`, default 0.85) or had not yet arrived when the run ended.
- **WebSocket reconnects** counts every failed connection attempt, including the attempts made every 0.5 s while the gateway was down during the planned crash.
- **Alerts after the restart** include `battery`, raised by simulated stations whose simulated battery is low. They are not about the gateway host.

## Errors

0 client-side errors.
The final stop exit code was -15: a negative value is the signal that ended the process.
uvicorn re-raises SIGTERM after its graceful shutdown, so −15 follows a clean stop.

## How to reproduce

```bash
python gateway/tests/endurance/run_endurance.py --minutes 30 --time-scale 10 --send-every 5 --out report.json
```
