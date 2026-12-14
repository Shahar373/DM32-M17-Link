<!-- SPDX-License-Identifier: MIT -->
# Gateway performance and reliability report (Phase 10.13)

> **SIMULATION, development container.** Every number here was measured on an **x86_64 development container**
> (4 CPUs, Python 3.13, Linux 6.18) against **virtual radios** (`m17link.peer_sim`), a **mock Telegram** and the
> real REST API and WebSocket over loopback. These are **not Raspberry Pi 5 measurements** and say nothing about RF.
> Run the same tool on the Pi (see "Reproduce") before relying on any of them.

## Tool

`tools/gateway_stress.py` runs eight phases against one live gateway process: the real `Gateway` plus uvicorn in a
thread on a free loopback port. Each phase:

- does a fixed amount of work with fixed seeds (seed 1234);
- runs once (no retry-until-pass);
- counts losses, duplicates and undetected corruption by comparing what was sent with what arrived, token by token.

A sampler reads RSS, CPU and queue depth every 0.5 s.

| Phase | What it does |
|---|---|
| outbound | 1000 messages through `POST /api/v1/messages` to simulated stations, with receipts requested |
| inbound | 1000 messages from simulated stations, relayed to the mock Telegram |
| websocket | 10 WebSocket clients (one deliberately slow) during the outbound and inbound phases |
| records | fill to 10 000 messages; API latency, pagination, retention, backup |
| disconnects | 20 radio unplug/replug cycles with messages in flight |
| restarts | 5 gateway stop/start cycles with 30 messages each |
| faults | a lossy, corrupting, duplicating channel (seeded), text and files both ways |
| long | 600 s of mixed traffic at about 1 iteration a second, with 2 WebSocket clients |

## Summary: final full run

The full run took 1150.7 s. **Verdict: PASS.** No phase lost a message silently, delivered a duplicate, or accepted
corrupted content.

| | Value |
|---|---|
| Startup to ready | 0.16 s |
| RSS peak / average (whole run) | 139.1 MB / 126.3 MB |
| CPU peak / average (whole run, % of one core) | 165.7 % / 19.6 % |
| Queue depth peak | 783 (outbound phase: 1000 messages submitted in 15.6 s) |
| Messages lost silently | **0** in every phase |
| Duplicates delivered | **0** in every phase |
| Undetected corruption | **0** in every phase |
| Messages reported DELIVERED without evidence | **0** |

## Results by phase

### Outbound: 1000 messages

- All 1000 messages DELIVERED, with a receipt from the station for each.
- Submit: 1000 POSTs in 15.6 s. POST latency p50 13 ms, p95 30 ms, p99 34 ms, max 68 ms.
- Throughput end to end: 14.9 messages/s.
- Queued → delivered: p50 26.5 s, p95 49.0 s, max 51.5 s. The gateway hands the radio one transmission at a time
  (the SDK's design), so a burst of 1000 drains in order. Latency is queue position, not processing time.
- A repeated POST with the same `Idempotency-Key` returned the same message.
- 0 lost, 0 duplicates, 0 corrupt. RSS peak 97.8 MB.

### Inbound: 1000 messages

- All 1000 stored, 30.5 messages/s.
- Sent by the station → stored by the gateway: p50 3.64 s, p95 3.83 s.
- Telegram relay: 1000 of 1000 arrived at the mock bot API, 0 duplicates, 0 corrupt.

### WebSocket: 10 clients, one of them slow

- 27 015 events were published during the outbound and inbound phases. Each fast client received 27 010: every
  event after it subscribed.
- 0 sequence gaps, 0 errors.
- Delivery latency (243 090 samples): p50 7 ms, p95 31 ms, p99 40 ms, max 283 ms.
- The slow client, which sleeps between reads, also received all 27 010 events with no drops. The kernel socket
  buffers absorbed the backlog, so the bus never overflowed for it. **The resync path (a RESYNC marker after a
  queue overflow) was not exercised by this run.** It is covered by the unit tests in `tests/gateway/test_events.py`.

### Records: 10 000 messages

| Endpoint (10 000 messages in the DB) | p50 | p95 |
|---|---|---|
| `GET /api/v1/messages?limit=50` | 5.4 ms | 7.8 ms |
| `GET /api/v1/messages?limit=50&peer=…` | 5.3 ms | 9.4 ms |
| `GET /api/v1/conversations` | 7.8 ms | 9.4 ms |
| `GET /api/v1/status` | 8.4 ms | 10.4 ms |
| `GET /api/v1/queue` | 4.1 ms | 5.3 ms |
| `GET /api/v1/devices` | 2.1 ms | 3.5 ms |
| `GET /api/v1/metrics` | 5.8 ms | 6.9 ms |
| `GET /api/v1/health` | 2.4 ms | 3.4 ms |

- Paging through 2000 messages took 0.152 s. A retention pass took 3 ms.
- Database: 9.79 MB plus a 4.75 MB WAL file.
- Online backup: 0.048 s, 11.2 MB, `PRAGMA integrity_check` = ok.

### Disconnects: 20 unplug/replug cycles

- Reconnect: p50 0.912 s, max 0.919 s. This is the adapter's reconnect back-off, not the time to detect the
  unplug. All 20 disconnects were logged.
- All 40 messages arrived at their stations. 19 of them were reported FAILED by the gateway: the unplug came while
  they were on the air, and the gateway cannot know they arrived. That is pessimistic but honest; see KNOWN_ISSUES B1.
- 0 duplicates. Before the fix in commit eadac4f, this phase **found a real bug**: 66 duplicates, because an
  authorized message waiting for the radio was handed to the SDK again after each reconnect. That fix has a
  regression test.

### Restarts: 5 gateway stop/start cycles, 150 messages

- States: DELIVERED 143, AWAITING_ACK 3, FAILED 4.
- 147 messages arrived. The 3 that did not were all reported FAILED: the stop came during their transmission.
- 1 message arrived but was reported FAILED (same cause).
- Stop: p50 0.21 s. Restart to ready: p50 0.07 s. Database integrity ok after every cycle.
- After restart, **no pending message was transmitted automatically**. In this run the authorization mode is
  `simulated-auto`, which exists only with the simulated radio.

### Faults: a seeded bad channel

The channel model used seed 1234:

| Parameter | Value |
|---|---|
| Loss | 3 % |
| Burst start / burst length | 1 % / 3 packets |
| Corruption | 2 % |
| Duplication | 2 % |
| Jitter | 10 ms |

The medium logged 817 packets: 66 corrupted, 92 lost and 42 lost in bursts.

- **Outbound** (200 messages): 172 DELIVERED and 28 AWAITING_ACK. 184 arrived. The 16 that did not arrive are all
  in a state that does not claim delivery (sent, unconfirmed). Every message that arrived without its receipt
  stays AWAITING_ACK: delivery is never inferred.
- **Inbound** (200 messages): 190 stored. The 10 missing ones are "sent" on the station's side, so the station
  does not claim delivery either.
- 0 corrupted messages accepted (CRC), 0 duplicates.
- **Files**: 6 of 6 transfers delivered byte-equal.
- **Delivered without evidence**: 0.

### Long run: 600 s

- 595 iterations, each with one outbound message (with a receipt request), one inbound message and two API reads.
- Outbound: 595 DELIVERED. The other 595 outbound rows, shown as SENT, are the receipts the gateway owes for the
  inbound messages, which request no receipt of their own.
- 0 lost, 0 duplicates, 0 corrupt, both ways.
- API read pair: p50 8.6 ms, p95 11.9 ms, max 16.1 ms.
- WebSocket: 16 108 events per client, no gaps.
- Main loop: worst step 22.8 ms, 0 loop errors.
- **RSS rose 129.1 → 138.7 MB, a trend of +593 KB/min after warm-up.** See "Memory" below.

## Memory: the long-run trend and what it was

The +593 KB/min trend in the long run was investigated, not accepted. Here is what was measured, in order,
including a hypothesis that turned out wrong.

1. **A real leak, small.** The gateway kept a map from SDK message ids to its own ids. A message sent with no
   receipt request (such as the receipts the gateway owes) is final at SENT, but its entry was never removed: one
   entry per message, forever. Fixed in commit 327f2fc:
   - the entry is dropped at SENT;
   - a once-a-second trim keeps only ids the bounded SDK history still knows;
   - the arm-request set is trimmed too.

   A regression test fails without the fix. On its own it was worth only about 100 bytes per message.
2. **A wrong hypothesis.** RSS kept rising after that fix while the count of gc-tracked Python objects stayed flat.
   SQLite's page cache was suspected. Forcing `PRAGMA cache_size` down to about 100 KiB changed nothing, so the
   hypothesis was dropped. (gc counts also miss untracked objects: strings, numbers, and tuples and dicts of
   them.)
3. **Where the memory went** (tracemalloc over 500 step-driven round trips, Python 3.13 and 3.11 alike):
   - **about 70% was held by the simulated stations**: their `log.sent` and `log.received` lists, which grew by one
     entry per message forever;
   - the simulated medium's replay log grew by 4 entries per round trip, about 1 MB per 1000 round trips, until
     its cap;
   - the gateway's own share moved between call sites when the code changed. A walk over every list, dict and set
     reachable from the gateway (`core`, the radio adapter, the SDK history, the event ring) found **no container
     growing** except the simulated medium's log.
4. **Fixed in the simulation** (commit 6cad33a): station logs are bounded (5000 entries per direction, 50 files).
   The medium log was already capped (trimmed to 10 000 entries at 20 000).
5. **Plateau.** In the step-driven loop, RSS rose about 1.1 MB per 1000 round trips until the medium log reached
   its cap, then stopped: 58.8 MB after 5000 round trips, 58.9 MB after 6000.

The process measured by `gateway_stress.py` also contains the measuring harness, so its trend is not the gateway's
alone. The harness keeps every WebSocket latency sample, about 32 000 floats in 600 s, plus API latencies and
sampler data.

### After the fixes: a 30-minute soak

`gateway_stress.py --only long --long-seconds 1800`, in a fresh process, after commits 327f2fc and 6cad33a. RSS was
also read from outside the process once a minute.

- **Verdict: PASS.** 1791 iterations: 1791 outbound messages DELIVERED and 1791 inbound stored, 0 lost, 0 duplicates,
  0 corrupt. WebSocket: 48 480 events per client, no gaps. API read pair p50 11.1 ms, p95 16.3 ms. Worst main loop step
  29.7 ms, 0 loop errors. CPU average 15.9 %.
- RSS by minute:

  | Minute | 0 | 1 | 5 | 10 | 15 | 20 | 25 | 30 |
  |---|---|---|---|---|---|---|---|---|
  | RSS (MB) | 80.5 | 86.0 | 89.9 | 92.3 | 94.4 | 96.7 | 98.8 | 100.3 |

- **The rate falls** but had not reached zero by 30 minutes: about 1 MB/min in the first 5 minutes, 0.45 MB/min from
  minute 10 to 20, 0.32 MB/min from 20 to 30.
- Part of what still grows is known and bounded:
  - the harness's own latency lists (about 0.1 MB/min);
  - the simulated medium's log, which reaches its 20 000-entry cap only after about 55 minutes at this traffic rate;
  - SQLite's page cache, filling as the database grows from empty, up to its 2 MiB limit per connection.
- **The rest is not attributed.**
- **Conclusion:** the gateway's own data structures are bounded (measured), and the growth slows. That it levels off
  completely is **not shown** by a 30-minute run on x86. A soak of 24 hours or more on the Pi is listed as a hardware
  action.

An earlier 600 s run in a fresh process, with only the first fix, showed a trend of +721 KB/min (79.3 → 91.8 MB). The
full-run figure of +593 KB/min started at 129 MB, after the other phases, so the two are not comparable.


## Disclosures

- **The verdict criterion was refined after the first full run.** The first full run (1028 s) failed with
  "restarts: lost 2". A per-message classification showed that both messages were *reported FAILED* by the gateway
  (the stop came mid-transmission), not lost silently. The verdict now fails on **silent** loss: a message that did
  not arrive while the gateway claims anything other than failure. Every non-arrival is still counted and shown.
  The re-run of that phase passed with 0 silent losses. Outbound and long on a clean channel still fail on *any*
  non-delivery.
- In the first full run, a package install in the same container overlapped the disconnect phase. Its numbers are
  not used here.
- The slow-client resync path was not reached in this run (see WebSocket).
- Queue-to-delivery latency in the outbound phase reflects a burst of 1000 against a radio that sends one
  transmission at a time. It is not per-message processing cost.
- All radio timing comes from the simulated medium's air-time model. It is not a measurement of a DM32 or of RF.

## Voice codec timing

Codec2 encode and decode times for 3 to 60 s at 3200 and 1600 bit/s are in
[VOICE_MESSAGES.md](VOICE_MESSAGES.md#encode-and-decode-time). They were measured on the same x86 container, which
is not a Pi.

## Reproduce

```sh
python3 tools/gateway_stress.py --json stress.json          # full run, about 19 minutes
python3 tools/gateway_stress.py --quick                     # CI size, about 1 minute
python3 tools/gateway_stress.py --only long --long-seconds 3600
```

On the Raspberry Pi 5, run the full command and attach `stress.json` to the hardware report, labeled as a Pi
measurement.
