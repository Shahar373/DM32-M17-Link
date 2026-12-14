<!-- SPDX-License-Identifier: MIT -->
# Offline demo and simulation

Everything here runs on one computer with **no radio, no RF, no Internet and no real Telegram**. Simulated radios
(`m17link.peer_sim`: virtual radios on a shared simulated medium, each with the real SDK and KISS stack), a mock
Telegram (no socket), and the real gateway, API, WebSocket and dashboard. Simulated data is labelled as such in the
dashboard (a yellow banner), in every API answer (`"simulated": true`) and in every Telegram answer.

## One command

```bash
cd gateway
python3 -m m17link_gateway demo --scenario
```

It prints `http://127.0.0.1:8017/#token=...`; open it. Three stations (4X1AAA, 4X1BBB, 4X1CCC) talk now and then.
In the default mode every transmission waits for **you** (Queue: Authorize) and for **the radio's operator**
(simulation panel: Confirm Host TX), exactly as with a real radio. `--auto` makes the simulated operators authorize
everything (for watching traffic flow). `--port`, `--data-dir` and `--token-file` as needed.

Requirements: Python 3.11+, `pip install -r gateway/requirements.txt`, the C core built
(`cmake -S . -B build && cmake --build build --target m17link_core`), and for voice `libcodec2`
(`tools/scripts/build_codec2.sh` or the distribution's package).

## The headless check

```bash
python3 -m m17link_gateway demo-check          # or --json
```

| # | Scenario | Passes when |
|---|---|---|
| 1 | main flow | radio A (Hebrew) -> gateway -> database -> dashboard event -> Telegram -> reply -> queue -> nothing sent before authorization -> /approve -> radio operator confirms -> radio A has it -> DELIVERED with every evidence timestamp in order |
| 2 | file from radio B | 2400 B over APL, byte-equal, the sender sees DELIVERED |
| 3 | voice message | 10 s Codec 2 3200 to radio C, byte-equal container |
| 4 | gateway restart | a pending message survives, is **not** sent after the restart, waits for a new authorization, then DELIVERED |
| 5 | radio disconnect | unplug: WAITING_FOR_RADIO; replug: reconnects and delivers |
| 6 | Telegram outage | held QUEUED during the outage, SENT after it |
| 7 | expiry | a message with a 1 s TTL becomes EXPIRED, never transmitted |
| 8 | duplicate Telegram update | one update delivered three times: one message |
| 9 | concurrent users | 3 users, 30 interleaved updates: 20 messages, 10 status answers |
| 10 | queue overflow | limit 20: 20 accepted, 10 refused with 429, nothing dropped silently |
| 11 | corrupted voice message | the container's CRC-32 refuses it: stored as a file, not decoded, logged |

Last run (x86 development container): 11/11 PASS. It is also a test (`tests/gateway/test_demo.py`).

## The stress run

`python3 tools/gateway_stress.py` (about 20 minutes; `--quick` about 6). Results:
[PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).

## What the simulation does not prove

- Real RF: timing on air, collisions, fading, the radio's own scheduler. The medium models loss, bursts, bit flips,
  duplicates and jitter with fixed seeds; it is not a channel measurement.
- The real radio firmware's KISS behaviour under load (the virtual radio implements the documented protocol).
- The real Telegram service (rate limits, network errors, message formatting quirks).
- Raspberry Pi performance: every number was measured on an x86 development container.
