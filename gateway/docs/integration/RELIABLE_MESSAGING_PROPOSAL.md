# Proposal: immediate addressed acknowledgements, bounded retries, duplicate suppression

**Status: a proposal for the owner and the firmware session. Nothing here is implemented, and nothing changes the
current RF validation.** No new protocol is introduced: every byte below is already specified in
[M17LINK_VD.md](../../../docs/protocol/M17LINK_VD.md) and [APP_LAYER.md](../../../docs/protocol/APP_LAYER.md)
(read-only for this session). Labels: SPEC = what those documents say; GATEWAY = what this repository does today;
PROPOSAL = new.

## 1. What already exists

| Piece | Where | What it says |
|---|---|---|
| Message id | VD §1 (SPEC) | `id:u16`, "the sender's message number (duplicates and receipts refer to it)" |
| ACKREQ | VD §1 flags bit 0 (SPEC) | the sender asks for a receipt |
| DST | VD §1 flags bit 1 (SPEC) | a 48-bit destination follows the id; the receiver answers a message addressed to it |
| Receipt | VD type 6 `ack` (SPEC) | `acked_id:u16 result:u8` with result 0 ok, 1 duplicate, 2 rejected |
| Receiver duplicate rule | VD §1 (SPEC) | same (source, id, type) in the last 10 minutes, 16 remembered: counted as a duplicate; a duplicate that asked for a receipt is answered "duplicate" |
| Text size | VD type 1 (SPEC) | UTF-8, 1 to 80 bytes. Hebrew is two bytes per letter, so about **40 Hebrew letters** |
| Carriage | VD §3 (SPEC) | an M17 packet of type 0x00 (RAW) holding one whole message |
| Plain text | VD §3 (SPEC) | plain text without a receipt goes out as a standard **M17 SMS (type 0x05)**; there is no acknowledgement mechanism for it |
| Radio's receipt timing | VD §4 (SPEC) | the DM32's ack is queued as stream data and **leaves with that radio's next 1600 voice transmission**; it does not key the transmitter. It is **not immediate** |
| Fragment layer | APP_LAYER (SPEC) | host-side DATA/ACK/CANCEL/QUERY with a selective bitmap, `ack_timeout`, `max_retries`, receive-side dedup of the last 256 (source, id); `@ALL` refuses confirmed mode; "a receive-only SDR cannot acknowledge" |
| Gateway message states | `core/messages.py` (GATEWAY) | CREATED, QUEUED, TRANSMITTING, TRANSMITTED, ACKNOWLEDGED, FAILED, EXPIRED, CANCELLED, DELIVERY_UNKNOWN. `ACKNOWLEDGED` is "an acknowledgement frame from the addressed station for this message's wire id. Never inferred" and `acknowledged(src, ref_id)` already exists |
| Gateway inbound dedup | `core/messages.py` (GATEWAY) | key `in:vd:<src>:<vd_id>` within `messaging.dedup_window_s` |
| Gateway retries | `core/messages.py` (GATEWAY) | bounded (`max_attempts`, back-off `retry_backoff_s`), only for failures the radio reports (the message did not leave); a TRANSMITTED message is never re-sent automatically |
| What the gateway sends today | `radio/modem.py` (GATEWAY) | text as an M17 SMS (0x05); no VD packet, no ACKREQ, so no receipt can come back |

## 2. Compatibility assessment

- **ACKREQ, DST, id and the ack message are enough.** Nothing needs to be invented for a request and a receipt; the
  gateway has to learn to *send* a VD text packet with ACKREQ and DST and to *recognise* a type 6 ack. Receiving VD
  packets (location, text) is already implemented for decoding; the ack match goes through `acknowledged()`.
- **The one gap is timing, and it is the radio's.** The DM32 holds its receipt until its next 1600 voice transmission.
  That is never "immediate", and for an unattended gateway it may be never. An immediate ack needs a **firmware change**
  (section 5); the gateway cannot create it.
- **The text limit is real.** 80 bytes is about 40 Hebrew letters. Longer text cannot be one VD message. Options, not
  chosen here: keep longer text as a plain SMS with no receipt (honest label "no receipt"), or use the APP_LAYER
  fragment layer on a bearer that can carry it. This proposal covers VD text only.
- **A plain SMS has no receipt, and the gateway must not pretend it has.** Broadcast (`@ALL`) and any message sent as
  plain SMS stay TRANSMITTED with the "no receipt" label.

## 3. Proposed behaviour (gateway side, PROPOSAL)

1. **Opt-in per gateway and per station.** A switch `messaging.reliable.enabled = false` (default). A station is
   "ack-capable" only when the operator marks it so or when a receipt from it has been seen. Anything else is sent as a
   plain SMS, as today.
2. **Send.** For an ack-capable station and text of at most 80 bytes: one VD text packet, `ACKREQ` and `DST` set, a new
   `id:u16`. The id comes from a counter kept in the database (it survives a restart) and is not reused inside the
   receiver's 10-minute window. State TRANSMITTED, then `ACKNOWLEDGED` when a type 6 ack with that `acked_id` arrives
   from that station (result 0 ok, or 1 duplicate: both count as delivered, with the result in the detail; result 2
   rejected is a failure with a reason).
3. **Bounded retries.** If no ack arrives within `ack_timeout_s`, the same message is sent again **with the same id**
   (so the receiver's duplicate rule answers "duplicate" instead of showing it twice), up to the existing
   `messaging.max_attempts`, with the existing back-off, and never past the message's own expiry. A retry passes the full
   gate again: armed, budgets, listen before talk (unknown channel means wait). The last failure is
   DELIVERY_UNKNOWN or FAILED with the honest reason; it is never shown as delivered.
4. **No retry without an acknowledgement mechanism.** A plain SMS, a broadcast, and any message to a station that is not
   ack-capable are never repeated automatically. A person can retry by hand, as today.
5. **Duplicate suppression.** Inbound: the existing key and window, aligned with the radio's rule (10 minutes). Outbound:
   the same id on every retry. A received message that asked for a receipt is answered once per attempt (section 4).
6. **Telegram wording.** "Sent, receipt received", "sent, no receipt", "sent, receipt missing after N tries". Never
   "delivered" for a Bot API acceptance or for a transmission alone.

### 3a. The gateway's own receipts (a received message that asks for one)

When a VD text addressed to the gateway arrives with ACKREQ, the gateway may answer with a type 6 ack (DST = the sender).
That is an automatic transmission, so it passes the **same gate as every other**: physical TX enabled, armed, budgets,
listen before talk. An ack is small and has the highest priority in the queue (the architecture already puts control
and ack first). It is rate-limited and never sent while the TX inhibit is on. Unattended acking is an unattended
transmission and is covered by the G16 rule: physical unattended transmission is not authorized.

## 4. Timing: why the new instrumentation comes first

An immediate ack arrives while the gateway's receiver has only just come back from its own burst. The ack window
(`ack_timeout_s`) and the peer's turnaround must be set from **measured** receiver recovery, not guessed. The timing marks
added in this round (`rx_recovery_s`, `full_rx_recovery_s`, `receiver_blind_s`) are exactly that input. Until a few
dozen real cycles exist (PL-16), any `ack_timeout_s` is a placeholder.

## 5. Request to the firmware session (not a change made here; nothing in `firmware/` was touched)

- **F7, immediate ack.** When a radio with "Send receipts" on receives a VD message addressed to it with ACKREQ, optionally
  transmit the type 6 ack **as a short packet right away** (listen before talk, the radio's usual TX checks) instead of
  queueing it for the next 1600 voice transmission. A setting, default as today. A capability bit so a host can tell.
- **F7a, the same id rule.** The ack's `acked_id` is the received id, and a repeated message (the same source and id) gets
  result 1 "duplicate" immediately too.
- **F7b, an honest cost.** An immediate ack keys the transmitter from a message-receive event. The firmware owner decides
  whether that is acceptable for the radio's own safety rules (the TX guard, the data-line/PTT findings of PR #26).

Without F7 the gateway can still send VD with ACKREQ, but a receipt arrives only when the operator next uses voice; the
retry loop would then run out of attempts before the ack comes. In that case the gateway must treat the station as **not**
ack-capable for retries.

## 6. Isolation and order of work

- Separate module and switch; the current text path and the RF validation steps (PL-14 to PL-16) are untouched.
- R0 (this document). R1: SIMULATION only: the simulator's world answers VD acks; unit tests for the state machine, the
  id counter, duplicates and the "no retry without an ack mechanism" rule. R2: the real ack path in a loopback with the
  modem (SYNTHETIC IQ). R3: one operator step on the Pi after PL-16 and after F7 exists in a firmware build. R4: only then
  an unattended policy question, which is a separate authorisation.
- Acceptance for R1: a broadcast is never repeated; a plain SMS is never repeated; a VD message with ACKREQ is repeated
  with the same id at most `max_attempts` times; a duplicate is shown once.

## 7. Open questions

1. Is the 80-byte limit acceptable for ack-capable messages, or is the fragment layer wanted for longer text?
2. Does the firmware owner accept F7, and with which TX safeguards?
3. Should the ack-capable flag be learned automatically from the first receipt, or set only by the operator?
4. The airtime budget: acks and retries use it. The proposal keeps the existing hourly budgets and urgent reserve.
