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

60-minute normal endurance on the fixed composite: see the section "Endurance result" appended below when finished.
