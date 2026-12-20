# Endurance run of the vehicle gateway (HOST measurement, profile `congestion`)

**Label: HOST.** These numbers come from a development container, **not** from a Raspberry Pi.
A Pi 5 has a different CPU, memory and storage. PI-5 in the hardware validation matrix is the Pi run.

**Generated** from `endurance-host-2h-congestion.json` by `gateway/tests/endurance/report_md.py`. Nothing in
this page was typed by hand. The raw samples are in the JSON file.

| Item | Value |
|---|---|
| Machine | Linux-6.18.44-fc-v2771-x86_64-with-glibc2.39, 4 CPUs, Python 3.13.18 |
| Started | 2026-12-17T15:07:52 UTC |
| Wall time | 7206.6 s (120.0 min requested) |
| Simulation time scale | 1.0× (simulated stations talk and move 1.0× faster) |
| Outgoing text rate | one message every 5.0 s through the REST API |
| Urgent text | one every 300 s |
| Voice upload | one 25 s message every 120 s |
| Out-of-order position injected | every 300 s (an older fix after a newer one) |
| Internet outage (simulated) | at 25% of the run, 600 s |
| Radio link outage (simulated) | at 60% of the run, 180 s |
| Gateway start to healthy | 0.63 s |

## Resources

| Metric | Value |
|---|---|
| Process RSS (MB): first sample / max / last | 67.8 / 86.2 / 84.5 |
| CPU time before the crash | 26.98 s over 3600.1 s wall (0.7 % of one core) |
| CPU after the restart (% of one core) | 0.8 |
| Database incl. WAL (MB): first sample / last | 0.366 / 5.623 |
| Incoming messages stored / positions stored | 309 / 1464 |
| RSS growth after the restart, from +10 min to the end | 79.8 → 84.5 MB over 50 min (+5.7 MB/h) |
| Database growth over the whole run | 0.366 → 5.623 MB (+2.63 MB/h, including WAL) |

## Queue behaviour

| Metric | Value |
|---|---|
| Queue depth: max / at the end | 200 / 200 |
| Longest wait of the oldest queued message | 3600.6 s |
| Transmissions (from tx_log) / most in any 60 min | 139 / 111 (limit 120) |
| Most airtime in any 60 min | 335.2 s (limit 360 s) |
| Urgent messages: sent / states at the end | 6 / ACKNOWLEDGED 5, TRANSMITTED 1 |
| Urgent POST → TRANSMITTED (s): n / median / max | 6 / 0.162 / 1.322 |
| Voice messages: posted / states at the end | 60 / EXPIRED 28, QUEUED 15, TRANSMITTED 17 |
| Refused by the API (code: count) | text:429:queue_full 938, urgent:429:queue_full 18 |
| Out-of-order positions: injected / newer fix stayed current / older fix shown as current | 24 / 22 / **2** (must be 0; this run used the older age-based check, see ENDURANCE_HOST_2H_NOTES.md) |
| Telegram outbox states at the end | SENT 352 |
| Outages injected | internet at 1800 s, link at 4320 s |

Queue over time (every ~9 min):

| t (min) | depth | oldest wait (s) | held | waiting (reason: count) | voice queued | TX last hour | airtime last hour (s) | internet | radio |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0.0 | 0 | - | 0 | 0 | 0 | online | tx |
| 9 | 9 | 40.0 | 0 | budget_reserved | 1 | 108 | 117.2 | online | connected |
| 18 | 119 | 590.0 | 0 | budget_reserved | 5 | 110 | 117.5 | online | connected |
| 28 | 200 | 1140.0 | 0 | budget_reserved | 10 | 111 | 117.7 | online | connected |
| 37 | 200 | 1690.6 | 0 | budget_reserved | 15 | 111 | 117.7 | offline | connected |
| 46 | 200 | 2240.0 | 0 | budget_reserved | 15 | 111 | 117.7 | online | connected |
| 55 | 200 | 2790.0 | 0 | budget_reserved | 15 | 111 | 117.7 | online | connected |
| 64 | 200 | 3290.0 | 0 | - | 9 | 75 | 262.0 | online | tx |
| 73 | 199 | 3595.0 | 0 | radio_unavailable | 9 | 29 | 329.7 | online | reconnecting |
| 82 | 200 | 3600.0 | 0 | budget_reserved | 13 | 29 | 329.7 | online | connected |
| 92 | 200 | 1880.0 | 0 | budget_reserved | 15 | 28 | 329.5 | online | connected |
| 101 | 200 | 2430.0 | 0 | budget_reserved | 15 | 28 | 329.5 | online | connected |
| 110 | 200 | 2980.0 | 0 | budget_reserved | 15 | 28 | 329.5 | online | connected |
| 119 | 200 | 3530.0 | 0 | budget_reserved | 15 | 28 | 329.5 | online | connected |
| 120 | 200 | 3570.0 | 0 | budget_reserved | 15 | 28 | 329.5 | online | connected |

## Latency and throughput

| Metric | Value |
|---|---|
| WebSocket events received | 9509 |
| Event latency, publish to client (ms): median / p95 / p99 / max | 1.02 / 3.2 / 4.6 / 20.86 |
| WebSocket sequence gaps (missed events) | 0 |
| WebSocket reconnects (includes the planned crash) | 11 |
| Messages sent through the API | 502 |
| POST → TRANSMITTED (s): n / median / p95 / max | 116 / 0.162 / 3262.283 / 3477.869 |
| POST → ACKNOWLEDGED (s): n / median / p95 | 85 / 2.54 / 21.735 |
| Outgoing states at the end | ACKNOWLEDGED 90, EXPIRED 186, QUEUED 200, TRANSMITTED 32 |
| Events by type | log 13, message.new 816, message.state 1027, network.state 2, position.new 1459, radio.rx 2040, radio.state 279, radio.tx 277, sim 28, station.update 1809, status 875, system.metrics 719, telegram.state 2, voice.new 101, voice.state 62 |

## Crash recovery (SIGKILL halfway, with messages queued)

| Check | Result |
|---|---|
| Restart to healthy | 0.72 s |
| Messages queued just before the kill | 0 |
| Their states after the restart |  |
| Sent automatically after the restart | **0** (must be 0) |
| Alerts after the restart | unclean_stop, held, battery, battery, queue_congested |

## How to read these numbers

- **The queue grows by design.** The runner posts 720 messages per hour (one every 5 s), and the simulated stations add their own traffic. The TX budgets (`radio.max_tx_per_hour` and `radio.max_airtime_s_per_hour`, counted in real time and not scaled, with a reserve kept for urgent messages) stop the scheduler. Messages then wait in QUEUED (the head of the queue shows the reason, e.g. `budget_reserved`) until they are sent, expire at their TTL, or the API refuses new ones with 429 `queue_full` at the queue limit. This is what drives the high p95/max of POST → TRANSMITTED and the QUEUED count at the end. The median shows the latency while the budget had room.
- **TRANSMITTED without ACKNOWLEDGED** are transmissions whose simulated ACK did not arrive (`simulation.ack_probability`, default 0.85) or had not yet arrived when the run ended.
- **WebSocket reconnects** counts every failed connection attempt, including the attempts made every 0.5 s while the gateway was down during the planned crash.
- **Alerts after the restart** include `battery`, raised by simulated stations whose simulated battery is low. They are not about the gateway host.

## Errors

5 client-side errors. First ones: pre-crash send: <HTTPError 429: 'Too Many Requests'>; pre-crash send: <HTTPError 429: 'Too Many Requests'>; pre-crash send: <HTTPError 429: 'Too Many Requests'>; pre-crash send: <HTTPError 429: 'Too Many Requests'>; pre-crash send: <HTTPError 429: 'Too Many Requests'>
The final stop exit code was -15: a negative value is the signal that ended the process.
uvicorn re-raises SIGTERM after its graceful shutdown, so −15 follows a clean stop.

## How to reproduce

```bash
python gateway/tests/endurance/run_endurance.py --minutes 120 --profile congestion --time-scale 1 --send-every 5 --out report.json
```
