# Endurance run of the vehicle gateway (HOST measurement, profile `realistic`)

**Label: HOST.** These numbers come from a development container, **not** from a Raspberry Pi.
A Pi 5 has a different CPU, memory and storage. PI-5 in the hardware validation matrix is the Pi run.

**Generated** from `endurance-host-2h-realistic.json` by `gateway/tests/endurance/report_md.py`. Nothing in
this page was typed by hand. The raw samples are in the JSON file.

| Item | Value |
|---|---|
| Machine | Linux-6.18.44-fc-v2771-x86_64-with-glibc2.39, 4 CPUs, Python 3.13.18 |
| Started | 2026-12-17T15:07:52 UTC |
| Wall time | 7205.1 s (120.0 min requested) |
| Simulation time scale | 1.0× (simulated stations talk and move 1.0× faster) |
| Outgoing text rate | one message every 120.0 s through the REST API |
| Urgent text | one every 1800 s |
| Voice upload | one 20 s message every 1200 s |
| Out-of-order position injected | every 600 s (an older fix after a newer one) |
| Internet outage (simulated) | at 25% of the run, 300 s |
| Radio link outage (simulated) | at 60% of the run, 120 s |
| Gateway start to healthy | 0.53 s |

## Resources

| Metric | Value |
|---|---|
| Process RSS (MB): first sample / max / last | 67.8 / 80.8 / 79.9 |
| CPU time before the crash | 19.86 s over 3600.1 s wall (0.6 % of one core) |
| CPU after the restart (% of one core) | 0.6 |
| Database incl. WAL (MB): first sample / last | 0.366 / 5.341 |
| Incoming messages stored / positions stored | 332 / 1530 |
| RSS growth after the restart, from +10 min to the end | 76.5 → 79.9 MB over 50 min (+4.1 MB/h) |
| Database growth over the whole run | 0.366 → 5.341 MB (+2.49 MB/h, including WAL) |

## Queue behaviour

| Metric | Value |
|---|---|
| Queue depth: max / at the end | 1 / 0 |
| Longest wait of the oldest queued message | 0.0 s |
| Transmissions (from tx_log) / most in any 60 min | 74 / 40 (limit 120) |
| Most airtime in any 60 min | 86.2 s (limit 360 s) |
| Urgent messages: sent / states at the end | 4 / ACKNOWLEDGED 2, TRANSMITTED 2 |
| Urgent POST → TRANSMITTED (s): n / median / max | 4 / 0.162 / 0.162 |
| Voice messages: posted / states at the end | 6 / TRANSMITTED 6 |
| Refused by the API (code: count) | none |
| Out-of-order positions: injected / newer fix stayed current / older fix shown as current | 12 / 12 / **0** (must be 0; this run used the older age-based check, see ENDURANCE_HOST_2H_NOTES.md) |
| Telegram outbox states at the end | SENT 379 |
| Outages injected | internet at 1800 s, link at 4320 s |

Queue over time (every ~9 min):

| t (min) | depth | oldest wait (s) | held | waiting (reason: count) | voice queued | TX last hour | airtime last hour (s) | internet | radio |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0.0 | 0 | - | 0 | 0 | 0 | online | tx |
| 9 | 0 | 0.0 | 0 | - | 0 | 6 | 20.9 | online | connected |
| 18 | 0 | 0.0 | 0 | - | 0 | 12 | 21.9 | online | connected |
| 28 | 0 | 0.0 | 0 | - | 0 | 17 | 42.6 | online | connected |
| 37 | 0 | 0.0 | 0 | - | 0 | 22 | 43.4 | online | connected |
| 46 | 0 | 0.0 | 0 | - | 0 | 27 | 44.2 | online | connected |
| 55 | 0 | 0.0 | 0 | - | 0 | 33 | 65.2 | online | connected |
| 64 | 0 | 0.0 | 0 | - | 0 | 39 | 66.1 | online | connected |
| 73 | 0 | 0.0 | 0 | - | 0 | 39 | 66.1 | online | reconnecting |
| 82 | 0 | 0.0 | 0 | - | 0 | 39 | 66.1 | online | connected |
| 92 | 0 | 0.0 | 0 | - | 0 | 39 | 66.1 | online | connected |
| 101 | 0 | 0.0 | 0 | - | 0 | 39 | 66.1 | online | connected |
| 110 | 0 | 0.0 | 0 | - | 0 | 39 | 66.1 | online | tx |
| 119 | 0 | 0.0 | 0 | - | 0 | 39 | 66.1 | online | connected |
| 120 | 0 | 0.0 | 0 | - | 0 | 39 | 66.1 | online | connected |

## Latency and throughput

| Metric | Value |
|---|---|
| WebSocket events received | 7492 |
| Event latency, publish to client (ms): median / p95 / p99 / max | 1.26 / 3.46 / 4.78 / 8.77 |
| WebSocket sequence gaps (missed events) | 0 |
| WebSocket reconnects (includes the planned crash) | 8 |
| Messages sent through the API | 60 |
| POST → TRANSMITTED (s): n / median / p95 / max | 59 / 0.162 / 0.164 / 0.449 |
| POST → ACKNOWLEDGED (s): n / median / p95 | 56 / 2.288 / 3.145 |
| Outgoing states at the end | ACKNOWLEDGED 62, DELIVERY_UNKNOWN 1, TRANSMITTED 6 |
| Events by type | log 8, message.new 400, message.state 267, network.state 2, position.new 1525, radio.rx 2128, radio.state 150, radio.tx 148, sim 16, station.update 1902, status 162, system.metrics 719, telegram.state 2, voice.new 51, voice.state 12 |

## Crash recovery (SIGKILL halfway, with messages queued)

| Check | Result |
|---|---|
| Restart to healthy | 0.63 s |
| Messages queued just before the kill | 5 |
| Their states after the restart | QUEUED/held 5 |
| Sent automatically after the restart | **0** (must be 0) |
| Alerts after the restart | unclean_stop, held, delivery_unknown, battery, battery |

## How to read these numbers

- **The queue stayed short.** The runner posts 30 messages per hour (one every 120 s) and the TX budget had room, so messages left the queue right away (deepest queue seen: 1).
- **TRANSMITTED without ACKNOWLEDGED** are transmissions whose simulated ACK did not arrive (`simulation.ack_probability`, default 0.85) or had not yet arrived when the run ended.
- **WebSocket reconnects** counts every failed connection attempt, including the attempts made every 0.5 s while the gateway was down during the planned crash.
- **Alerts after the restart** include `battery`, raised by simulated stations whose simulated battery is low. They are not about the gateway host.

## Errors

0 client-side errors.
The final stop exit code was -15: a negative value is the signal that ended the process.
uvicorn re-raises SIGTERM after its graceful shutdown, so −15 follows a clean stop.

## How to reproduce

```bash
python gateway/tests/endurance/run_endurance.py --minutes 120 --profile realistic --time-scale 1 --send-every 120 --out report.json
```
