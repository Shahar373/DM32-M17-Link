# DM32 host path: reliable messaging ownership (G-5) and device status (GET_DEVICE)

Round 10. Labels: **SIMULATION** (Gateway tests on a simulated DM32), **HOST** (the real firmware code compiled for the host, PR #44 composite),
**SYNTHETIC**, **HARDWARE**. Nothing here was run on a radio. HARDWARE: not verified.

## 1. The nine elements of the DM32 reliable path

| # | Element | Status in the Gateway | Where | Evidence |
|---|---|---|---|---|
| 1 | Capability bit 12 (RELIABLE) discovery | **done** | `radio/dm32/__init__.py` `reliable_requirements()` (bit 12 is the first requirement) | SIMULATION + HOST |
| 2 | Gateway host role declaration (`GET_INFO` with `ROLE_GATEWAY`, needs bit 10) | **done**, declared only while every requirement holds; withdrawn the moment one lapses | `_role_step`, `RadioAdapter.declare_role` | SIMULATION + HOST |
| 3 | Host-assigned wire message ids | **done** through `HostMessenger.compose_host` (R-SDK-1 below: the SDK has no parameter, so the id is set after its own compose) | `m17link_gateway/hostmsg.py` | SIMULATION + HOST |
| 4 | Standalone and applicable ACK handling (send an ACK, receive an ACK) | **done**: Gateway-composed ACK frames (`compose_ack`), received ACKs delivered as `RxFrame(ack_for, ack_result)` | `hostmsg.py`, `_on_vd_ack`, `transmit(kind="ack")` | SIMULATION + HOST |
| 5 | ACK result preservation (0 stored, 1 duplicate, other = refused) | **done** on the Gateway side; the SDK always sends result 0, so non-zero results use a copy of the SDK transmit tail (R-SDK-2) | `hostmsg._transmit` | SIMULATION |
| 6 | Retry ownership | **done**: `reliable_owner == "gateway"` only when the radio echoed role 1; every repeat keeps the original wire id, passes the scheduler and the TX gate (arm, inhibit, busy, quota) | `reliable_owner_now()`, `core/reliable.py` | SIMULATION + HOST |
| 7 | Receipt ownership | **done**: with the role declared the radio shows texts but does not acknowledge them, the Gateway acknowledges at the same moment (`send_receipts` is switched off in the SDK only after the radio echoed the role, and restored on withdrawal) | `_role_step`, `_on_vd_in` | SIMULATION + HOST |
| 8 | Late receipt after a restart | **done**: the receipt is matched by sender and wire id against persisted TRANSMITTED / DELIVERY_UNKNOWN rows and nothing is re-sent | `messages.acknowledged_wire` | SIMULATION |
| 9 | Duplicate suppression | **done**: a repeat is delivered once and re-acknowledged with result 1; a lost ACK is re-acknowledged, not re-delivered | `_on_vd_in`, `vd_repeat` | SIMULATION + HOST |

**Ownership is claimed only when sender and receiver halves are both live** (`reliable_owner_now()`): not while the role is merely wanted, not
before the radio echoed it, and (when the radio reports GET_DEVICE) not before the radio reports `ack_owner == gateway`. The dangerous state
(radio silent, Gateway unable to acknowledge) cannot arise: the role is declared by the same step that checks that the Gateway is enabled,
allowed (`messaging.reliable.allow_physical`), acknowledging (`send_acks`), TX enabled, TX gate open, armed and not inhibited, and it is
withdrawn when any of these lapses.

**Unsupported firmware** (no bit 12 or no bit 10): `reliable_owner = "none"`, the reason names the first missing requirement, a reliable
frame is **refused** (not attempted), plain texts are sent once and reported TRANSMITTED, never delivered.

**Default**: reliable messaging stays **off** (`messaging.reliable.enabled = false`). `allow_physical = false` by default as well.

### 1.1 Lost packets and lost ACKs are tested separately

* lost packet: the message is aired twice with the **same wire id**, the handheld shows it once, the Gateway ends ACKNOWLEDGED
  (`tests/integration/test_dm32_reliable.py`, SIMULATION; and HOST: `docs/integration/g5_composite_witness.py`, below);
* lost ACK: the handheld has the message, the Gateway repeats, the handheld re-acknowledges (result 1), the Gateway ends ACKNOWLEDGED, the
  handheld still shows it once;
* field text: the Gateway acknowledges with result 0 within the same pass; a repeat is acknowledged with result 1 and delivered once.

### 1.2 PR #44's real-firmware G-5 test

`test_b_lost_air_packet_is_repeated_by_the_gateway_q1_gateway_half` stays XFAIL **by test configuration**, not by a missing Gateway part:
its `PathB` config never sets `messaging.reliable.enabled` / `allow_physical`, and reliable messaging is off by default. With these two keys
set (`docs/integration/g5_composite_witness.py`, run in the composite of develop + this branch + PR #49/#50/#51/#44 against the real firmware
HOST build): **2 passed** (lost air packet repeated and ACKNOWLEDGED; field text acknowledged by the Gateway, handheld retries 0). The owner of
PR #44 should enable these keys in `bring_up` and flip the strict xfail; the witness test `..._one_attempt_no_repeat_honest_state` asserts
the *off by default* behaviour and still holds when reliable is not enabled. (G-6 is also fixed in that composite: its strict xfail XPASSes.)

## 2. Contracts requested from the SDK / firmware sessions (none edited from this branch)

* **R-SDK-1** `Messenger.compose(dst, text, receipt, wire_id=None)`: let the host choose the wire id (today the Gateway overwrites it after compose).
* **R-SDK-2** `Messenger.compose_ack(dst, acked, result)` with the result on the wire (today `result` is always 0, the Gateway copies the transmit tail).
* **R-SDK-3** observation hooks `on_ack(peer, acked, result, dup)` and `on_vd(...)` (today the Gateway overrides `_handle_vd`, which silently drops duplicates and never exposes the ACK result).
* **R-SDK-4 (bug)** with `send_receipts=True` the SDK queues owed receipts that nothing submits: latent growth of the 32-slot outbox. Not reproduced by a test here.
* **R-FW-1** when bit 13 is present, `ack_owner` in GET_DEVICE is the authoritative hand-over signal (used when valid).
* **R-FW-2** the role must be echoed in `GET_INFO` (`host_role`) and in GET_DEVICE `host_role_declared`; both are used.

## 3. GET_DEVICE (capability bit 13, opcode 0x0A, PR #50/#51) in the Gateway

* `radio/dm32/devstatus.py`: parser for record v1 (69-byte core + 5-byte ownership block), golden vector verified byte-for-byte; a field counts only with its valid bit, an unknown version or a short record refuses the **whole** record (`unknown`, never defaults).
* Polled read-only every 5 s, only with bit 13, only when the line discipline allows a write, never while the radio is busy; `UNKNOWN_OPCODE` stops polling; timeouts keep the old record, which ages to STALE (>3 polls).
* `GET /api/v1/radio/dm32` → `state.link` ∈ `healthy | limited | degraded | stale | unknown | unsupported_firmware | disconnected`, `state.role` ∈ `HANDHELD | GATEWAY | PC / TERMINAL | UNKNOWN`, `device.record` (as reported), `device.fresh`, `reliable` (owner, requirements), `rx_meta`.
* The host never selects the radio's role: the operator does. A Handheld / PC role withdraws the Gateway role and ownership.
* The simulator controls (`POST /api/v1/radio/dm32/sim`, cable, role key, incomplete answers, host restart) exist only on `sim --dm32`; any other backend answers 404. The page labels simulated data SIMULATED.
* Browser tests (SIMULATION, EN desktop + HE mobile): roles, cable pull and reconnect, host restart, incomplete and unknown-version answers, older firmware.

## 4. Round 11: matrix, SDK migration, long streams

**Scenario matrix (SIMULATION, `tests/integration/test_dm32_reliable_matrix.py`, 11 tests):** reliable disabled; wrong destination
(full path and responder); receipt results 0/1/2 inbound and outbound; host role loss on radio restart (needs an operator arm request
and queued traffic to re-arm); cable disconnect and reconnect; Gateway restart; authorization expiry; exactly one acknowledgement per
text. A watchdog fails any run in which the radio holds the gateway role while the Gateway cannot acknowledge for more than 2 s.
Lost original packet and lost ACK are in `test_dm32_reliable.py`. The firmware's own session timeout while the cable is out is a
firmware property: the Gateway cannot re-arm until the cable is back **and** traffic waits **and** the operator confirms.

**SDK migration (R-SDK-1..4, PR #56):** `hostmsg.py` detects `compose(wire_id=)`, `compose_ack(wire_id=)`, `on_ack` and `on_vd` and
uses them when present (`sdk_interfaces()`, shown in the API as `reliable.sdk`). The old workaround stays as the fallback until PR #56
is merged and validated: the native path passed 40 simulated tests (reliable, matrix, device) in a scratch merge of PR #56.

**Long PTT (G-3/G-6):** a received stream of up to **125 s** is kept whole; a longer one is cut at 125 s, the cut is counted
(`span_clamped`, in 40 ms stream frames), `tail_unknown` is set and `rx_clamped` counted. No silence is ever generated: duration comes
only from the frames delivered, so the queue cannot grow from a missing tail. `stats.loss` and the voice list's `loss` separate
measured loss, inferred loss, missing leading frames and the unknown tail; with no receiver metadata, `loss` is `null` (unknown, not zero).
