# G-5b: handheld → Gateway texts stuck at UNKNOWN (Round 12, P0)

Labels: **HOST** (real firmware code compiled for the host, real Gateway, PR #44 composite tooling) and **SIMULATION** (no radio, no RF).
Nothing here ran on hardware. **Independent verification is still required** (PR #44 owner flips its strict xfail; PR #23 stays open).

## Original witness

`tests/system_integration/test_g5.py::test_handheld_texts_at_a_normal_pace…` run with `--runxfail` on the composite with the
**unchanged** Gateway: 4 DELIVERED, then UNKNOWN ×3 (reproduced). On the fixed tree: 7/7 DELIVERED, 93 s.

## Causal chain (measured, `g5b_evidence/diagA*.json` timelines)

The hypothesis "10 s status poll vs 2 s channel-report age" is **not** the main cause: the ACK gate passed with a small report age even at 10 s.

1. An incoming text makes the line report "a call is being received" for ≈0.4–0.5 s (line rule 1 quiet window).
2. `armed_effective()` counted that window as "not authorized", so the role requirement `armed` failed and the 0.5 s evaluation tick
   withdrew the gateway role (`_role_want=False`). 31 withdrawals/re-declarations in 24 texts.
3. While `_role_want` was False the radio still echoed role 1 (silent period). `_gateway_role()` was False, so the text was
   presented through the plain inbound route with no ACK (`backend_cannot_ack`). Nobody acknowledged it, the handheld repeated and
   ended UNKNOWN. Sometimes the same text was presented twice by two routes (`dm32vd:` and `dm32:N`).

## Comparison (24 texts, 4–5.3 s apart; Gateway tree × polling)

| Config | Delivered | Unknown | First try | Duplicate presentations | Role declared / withdrawn |
|---|---|---|---|---|---|
| A. original, 10 s poll (default) | 14/24 | 10 | 10 | 1 | 32 / 31 |
| B. original, 1 s poll | 14/24 | 10 | 11 | 2 | 28 / 27 |
| C. original + demand-driven status only | 14/24 | 10 | 11 | 1 | 30 / 29 |
| D. event-driven status | **not supported by the firmware** (GET_STATUS has no push; RX_META exists only after the role is declared) | | | | |
| ownership fix only | 24/24 | 0 | 24 | 0 | 1 / 0 |
| fix, 10 s | 24/24 | 0 | 24 | 0 | 1 / 0 |
| fix, 1 s | 24/24 | 0 | 24 | 0 | 1 / 0 |

Raw results: `g5b_evidence/stress_*.json`; scripts: `test_diag_g5b.py`, `test_diag_stress.py` (run inside the PR #44 composite).
Polling alone (B) does not help. The ownership fix alone resolves it, polling then only changes latency.

## Design that was kept

* Authorization (`armed_effective(ignore_call=True)`) decides the role. The strict form (including "a call is being received")
  still gates every write (`device_tx_ready`, the stack gate and the channel freshness check are unchanged).
* Soft requirements (`tx_gate`, `device_status_fresh`) must stay failed for `ROLE_DEBOUNCE_S = 3 s` before the role is withdrawn;
  hard reasons (authorization lost, link down, role refused) withdraw at once.
* A stale or unknown channel is never "clear". The ACK sender waits (up to `ACK_WAIT_S = 12 s`, poll 0.25 s) for the gate instead
  of burning one of `ACK_TRIES = 3`; a refusal is a wait, not an attempt. After that it gives up and the sender's repeat asks again.
* An incoming ackreq text asks for a fresh channel report (`want_channel_report()`), within the normal line discipline
  (never while the radio is sending to us). It is retained but is not the fix.
* One inbound route per (peer, wire id) for 120 s (`dup_route`), so there is no duplicate user-visible delivery.
* Pending work is bounded (3 tries, 12 s, latency ring of 200).

## ACK latency breakdown

`responder.info()["latency"]` (last 20 of a ring of 200): `queued`, `delay_done`, `gate_ok`, `sent`, `tx_s`, `last_refusal`, `outcome`,
`tries`. Scheduler `TxTimeline` marks give queue/clear wait. Firmware processing and receipt arrival are only visible in the
composite (HOST); there is no hardware number.

## Endurance

60-minute normal endurance (real time, every safety limit unchanged, 2 % air loss each way, 10 Gateway restarts, 5 cable
removals, 4 radio reboots; HOST/SIMULATION; `g5b_evidence/endurance_fix_60min.json`):

| | Before (PR #44 acceptance, original Gateway) | After (this head) |
|---|---|---|
| handheld → Gateway delivered | 22 / 60 (57 presented) | **59 / 60** (1 UNKNOWN), ack latency p50 1.3 s, p95 6.8 s, max 7.3 s |
| Gateway inbound duplicates | 0 | 0 |
| Gateway → handheld acknowledged | 67 / 68 | **58 / 68**, the other 10 stay QUEUED |

The 10 QUEUED are **not a delivery failure of the radio path**: they wait with `budget_reserved`. With the unchanged default of
120 transmissions per hour and a 10 % reserve for urgent messages, normal traffic stops at 108 per hour. Before the fix the Gateway
sent only 22 receipts; now it sends one receipt per handheld text (about 59), so receipts plus 58 texts plus repeats reach the
hourly cap. Raising the budget was **not** done (a safety limit). Operators with a bidirectional rate of about one message per
minute each way need a higher `max_tx_per_hour` set deliberately; this is a configuration decision, recorded as K50.
One handheld text ended UNKNOWN (3 air packets were lost by injection; not analysed further here).
Duplicate re-ack on the firmware side: 1; handheld inbox duplicates: 1 (the radio's 12-entry ring).

Resource use: RSS 56 → 131 MB (+2.1 MB in the second half), CPU mean 5 %.

## PR #44 suite on this tree

`tests/system_integration` (without my two diagnostic files) on the composite with the fixed Gateway, 12 min 50 s, HOST/SIMULATION:
**165 passed, 2 skipped, 2 failed**. Both failures are expected consequences, neither is a hidden defect:

1. `test_g5.py::test_handheld_texts_at_a_normal_pace…` is a **strict XPASS** (the defect is fixed, so the strict xfail is red on
   purpose). Its owner (PR #44) must delete the marker and the line in `EXPECTED_XFAIL.txt`; this branch did not edit PR #44.
2. `test_paths.py::test_b_voice_is_an_unavailable_interface…` asserts `caps.rx_location is False`. Since Round 11/12 the DM32 backend
   reports `rx_location` true when the radio advertises RX_PACKET (F2 position forwarding), so that assertion is outdated; voice
   TX/RX stay false. To be updated by the PR #44 owner.
