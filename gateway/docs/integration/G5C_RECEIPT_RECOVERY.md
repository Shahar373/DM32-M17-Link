# G-5c: pending receipts across disconnect, authorization loss, reconnect and restart (Round 12, P1)

Labels: **SIMULATION** + unit/integration tests (`tests/integration/test_dm32_g5b_g5c.py`, `tests/unit/test_reliable_gateway.py`).
The real-firmware "cable removed with a receipt pending" scenario was **not re-run** on the fixed tree: Not verified.

Rule: **recovering evidence of a receipt is separate from re-sending user content.** Nothing here turns an unacknowledged
transmission into DELIVERED without a matching receipt.

| Event | Behaviour |
|---|---|
| Cable removed / link lost with a pending ACK we owe | The ACK wait is bounded (12 s, ≤3 sent frames) then `gave_up`; the sender repeats and is answered when the gate allows. |
| Cable removed with *our* message awaiting a receipt | The repeat is **held**, not consumed, for `REPEAT_HOLD_S = 90 s` (only if the owner was the Gateway, retries are on, tries < max and the message is unexpired). Owner back: the repeat goes out once with the same wire id. Otherwise `DELIVERY_UNKNOWN` (`delivery: receipt_unknown`, `repeat_held_s`). |
| Authorization lost / role withdrawn | Writes stay blocked by the unchanged gates; the role is withdrawn at once (hard reason). Pending work follows the rows above. |
| Reconnect | After a fresh GET_DEVICE record the 93-byte identity block (`rxack`: result, acked id, source, age) is read; a late receipt for a message **this Gateway sent to that station with that id** is delivered once to the message table (`receipt_recovered`, de-duplicated per (peer, id), TTL 600 s, shared with live receipts). Result 2 gives FAILED, 1 and 0 as documented. A wrong id or station changes nothing. |
| Host restart | `recover()` is unchanged: previously transmitted messages are never replayed; an unacknowledged one stays unknown. |

Counters (DM32 status `role.counters`): `repeat_held`, `receipt_recovered`, `debounced`, `dup_route`.

## Round 13: verification with the real firmware HOST implementation

Witness: `g5c_composite_witness.py` (copy into `tests/system_integration/` of the PR #44 composite; `SI_TREE=<composite>`; 2 min). HOST.

| Scenario | Result |
|---|---|
| Gateway text, the handheld's receipt lost on air, cable removed 25 s | Stays TRANSMITTED while the cable is out (no fabricated receipt). After replug and re-arm the held repeat goes out once with the same wire id (tx = 2); the handheld shows the text once; receipt arrives → ACKNOWLEDGED. `receipt_recovered` = 0 because the receipt never reached the radio: there was no evidence to recover. |
| Handheld text while the cable is out | Handheld state UNKNOWN, never DELIVERED; 0 presentations at the Gateway (nothing replayed). |

Not covered by this run: recovery of a receipt that the radio did store (covered by the unit/integration tests with the 93-byte identity block, SIMULATION).

## The single UNKNOWN of the 60-minute run (Round 13, no rerun)

The stored JSON has no per-message rows, so the exact message cannot be named. What the evidence allows: 4 of 60 handheld texts were never
presented at the Gateway (56 presented) and 3 packets were dropped on air by injection; the 30 s samples show `owner = none` right after
each of the 5 cable replugs (no automatic re-arm by design) and `host_role = 0` at the radio reboots. A handheld text sent in one of those
windows, or one whose every copy was lost, ends UNKNOWN, consistent with the Round 13 witness above (cable out → UNKNOWN, never DELIVERED).
Cause: **not determinable from the stored evidence**; the endurance runner should record per-message rows next time (K51).
