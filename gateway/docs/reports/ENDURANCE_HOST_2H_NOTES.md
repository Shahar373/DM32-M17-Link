# Notes on the two 2-hour endurance runs (HOST)

**Label: HOST / SIMULATION.** Development container (4 CPUs, Python 3.13, x86_64), simulator backend, mock
Telegram. These are not Raspberry Pi numbers (PI-5 in the hardware validation matrix is the Pi run).

The generated reports are [ENDURANCE_HOST_2H_REALISTIC.md](ENDURANCE_HOST_2H_REALISTIC.md) and
[ENDURANCE_HOST_2H_CONGESTION.md](ENDURANCE_HOST_2H_CONGESTION.md). The raw data is in their JSON files. This page
is written by hand. It explains what the generated pages cannot. Both runs used the same host at the same time,
and other work (test suites, browser runs) also ran on it at times. CPU and latency numbers include that load.

## 1. "Older fix shown as current: 2" in the congestion run is a measurement error, not a gateway fault

The runner injected an out-of-order pair every 300 s: a new fix, then a fix 40 s older. It then counted a
failure if the station's current position was 30 s old or more. That proxy is wrong when the simulated
receiver does not hear the pair. The simulator drops frames while the gateway transmits (half duplex), and in the
congestion profile the gateway transmits almost all the time.

The database of the run was kept, so it was checked directly (read-only):

| Check (station 4X5DEF, congestion run) | Result |
|---|---|
| Pairs injected | 24 |
| Pairs whose older fix was stored | 21 |
| Of those: older fix stored with `out_of_order = 1` | 21 / 21 |
| Of those: newer fix of the same pair also stored | 21 / 21 |
| Pairs with no frame from this station stored within ±30 s of the injection | 3 (not received) |
| Stored older fix that became the current position | **0** |

The current position is always the newest stored fix that is not flagged out of order (`LocationService.current`).
None of the 21 older fixes had that flag cleared. In the 3 unheard pairs, the current fix was the previous periodic
report, older than 30 s. The runner counted 2 of those as failures. The third happened to have a recent periodic
fix.

The realistic run had 12 / 12 pairs stored correctly, with every older fix flagged.

**Fixed in the runner.** `run_endurance.py` now compares the current fix with the track the gateway stored
(`GET /api/v1/tracks/{id}`). It counts unheard pairs separately as `not_received`. The two 2-hour JSON files
keep the old fields. They were not rewritten.
Two short runs checked the new check (HOST, not committed as reports). Congestion, 12 min: 3 injected, 1 newer fix
stayed current, 2 not received, 0 older shown as current. Realistic, 6 min: 1 injected, 1 newer fix stayed current, 0
older shown as current. Only these paths were exercised. No run produced a real violation, so the failure branch
was checked by reading the code, not by a run.

## 2. Congestion: the queue is bounded, and messages expire or are refused instead of piling up

- The queue reached its limit of 200 text messages after about 25 minutes and stayed there. The API then refused
  new messages with 429 `queue_full`: 938 normal and 18 urgent. Nothing queued was dropped silently.
- 186 text messages and 28 voice messages ended as EXPIRED at their TTL (3600 s text, 1800 s voice). The oldest
  wait never went past 3600.6 s.
- The TX budgets held. The busiest 60 minutes had 111 transmissions (limit 120, with a 10% urgent reserve) and
  335.2 s of airtime (limit 360 s).
- **Observation.** In the second hour, voice messages used most of the airtime budget: 329.5 s with only 28
  transmissions. Normal text then waited on `budget_reserved` until it expired. This is how the policy is
  written: airtime is shared and only urgent traffic has a reserve. If the operator wants text to stay usable
  during heavy voice traffic, a separate voice airtime share is needed. This is listed as an open item. It was not
  changed in this round.
- The 5 client-side errors in the congestion report are the runner's own pre-crash sends, which received 429
  `queue_full` because the queue was full. For the same reason, 0 messages were queued just before the crash in that
  run. The test "queued messages are not sent automatically after a crash" ran in the realistic run: 5 queued,
  5 held after the restart, 0 sent.

## 3. Growth

| | Realistic | Congestion |
|---|---|---|
| RSS max (MB) | 80.8 | 86.2 |
| RSS growth after the restart, +10 min to end | +4.1 MB/h | +5.7 MB/h |
| Database incl. WAL | +2.49 MB/h | +2.63 MB/h |

The RSS slope is measured over 50 minutes after the restart. That is too short to say whether it levels off, so
it is reported as measured and not extrapolated. The database grows with stored positions and messages. Retention
(`retention.*_days`: messages 90, positions 30, events and voice 14 days by default) removes old rows. It
runs every minute, but nothing in a 2-hour run is old enough to be removed.
