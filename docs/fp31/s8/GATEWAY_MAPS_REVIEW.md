<!-- SPDX-License-Identifier: MIT -->
# Vehicle gateway, maps and RF lab

Session 8, 2026-12-26. Revision `08b389239e9d8e097c8372f0bfbeaf17540edb17`. HOST, SIMULATION and SYNTHETIC, Python 3.11, on x86-64. No Pi, no radio, no real Telegram: the live transport class was
tried only against a closed port and a dummy server on `127.0.0.1`, with a made-up token. Findings in full: [FINDINGS](FINDINGS.md).

## Gateway: what holds

| Question | Result |
|---|---|
| Does queued traffic go out by itself after a restart, a lease, a cable loss? | **No path found.** Recovery runs before the radio opens; what was on its way is DELIVERY_UNKNOWN, what waited is held; the permission is not stored, TX inhibit is |
| After inhibit is cleared and the operator arms again, in the same run | texts younger than their lifetime (1 h) **do** go out. By design; the operator should know it |
| Cancel or hold during another transmission | neither row was sent |
| Repeats | database keys, so they survive a restart. A text without a number that is sent twice within 10 minutes is shown once, by design: a second identical call for help is not forwarded |
| Old Telegram commands | refused after 60 s, contents after 300 s; `/inhibit` always works |
| Back to the installed release | the database is the same version in both; new, killed, old, new: opened every time, the message stayed held. The old release does not know the cable's lease file |
| Cancellation, Python 3.11 | no swallowed cancellation in what was read; `aio.py` avoids the `wait_for` race of 3.11 |

## Gateway: what does not

| ID | Severity | Short |
|---|---|---|
| **S8-20** | **P1** | With the live transport every send that fails in an Internet gap is "uncertain" at once and never sent again by itself. Present in the installed release too |
| S8-21 | P2 | Taking back consent does not stop what already waits for Telegram, coordinates included |
| S8-22 | P2 | The station's location switch says "store and share", but storing, the positions list and the exports ignore it |
| S8-23 | P2 | An answer that is not JSON (a captive portal) leaves the row in SENDING, without an alert, until a restart |
| S8-24 | P3 | Live location "stopped" though Telegram refused; "retry" of an expired row says yes and sends nothing; uncertain rows are never purged; an error in a forwarding hook leaves no trace |

For all of these the reason is the same: **no test makes a request with the live Telegram class.** The mock is kinder than the network.

## Maps and lab

| Subject | Result |
|---|---|
| Provenance | kept apart in the store, the CSV and the report; **lost in GPX** (S8-28) |
| CRC counters | cumulative counters are differenced; a first reading is "unavailable". S6-5 is fixed |
| Clock (S6-7) | **open, confirmed.** One text that came 30 s late gives an offset of 30.0 s with an uncertainty of **0.0**, and calls are credited to the wrong transmissions (S8-27) |
| Intervals (S6-8) | **open, and wider than documented.** The "95 %" voice interval covers 70 % at 5 calls with bursty loss, and 87 % at 30, which is the comparison's own minimum (S8-25) |
| Two receivers | **new:** a call that the radio and the SDR heard is counted twice as delivery in summary, comparison and report: 0.795 on 60 "transmissions" where the radio got 0.60 of 30 (S8-26) |
| Missing transmit evidence | shown as unknown, not as loss or delivery |
| Bad imports (S6-9) | fixed: five kinds refused, the views still work |
| Bad map files (S6-11) | open, P3: NaN bounds and wrong tile types raise in the check. The gateway's start is not affected |
| Export privacy | the lab withholds coordinates of a station that is switched off; the gateway's own exports do not (S8-22) |
| Size | above 50,000 records CSV and preview are cut without a word (S8-28). Times on a Pi are not known |

**No range or delivery figure from this lab may be published before S8-25, S8-26 and S8-27 are closed.** Collecting raw records is harmless: they keep what is needed to compute again.

## Tests

| Suite | Passed | Skipped |
|---|---|---|
| `gateway/tests/unit` | 652 | 0 |
| `gateway/tests/integration`, FP3.1 files | 194, and 6 that failed for a wrong path of ours; the files passed when repeated | 1 |
| Restart, retention, HD DATA, receivers, telemetry, export | 226 | 11, no firmware tree |
| `tests/station_map` | 177 | 0 |

Mutations: 16 tried, 15 caught. The survivor: a network error while a live location is being stopped.

Not checked: a Pi, SD card, LTE, real Telegram, 5ea1b0d firmware on a radio with this gateway; browser and endurance suites were not repeated here, their CI results are in [VALIDATION_REVIEW](VALIDATION_REVIEW.md).
