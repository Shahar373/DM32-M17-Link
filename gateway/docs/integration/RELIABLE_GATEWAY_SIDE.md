# Reliable addressed messaging: the Gateway side (review of PR #40 and what is implemented)

**Labels:** SIMULATION (the simulator backend and simulated peers) and HOST (unit tests). **Nothing is verified on a radio,
nothing was transmitted, and no physical backend takes part yet.** Off by default (`messaging.reliable.enabled = false`).
Contract reviewed: `docs/protocol/RELIABLE_MESSAGING.md` of PR #40 (branch `claude/reliable-messaging`, **not merged** when this
was written; the review is of that branch's text, section 8 "Integration contract for the Gateway and SDR sessions").

## 1. Review of the PR #40 contract (Gateway session)

| # | Point | Verdict |
|---|---|---|
| 1 | VD v1 unchanged on the wire (ACKREQ, DST, id u16, type 6 `acked_id result`) | Accepted. The Gateway adds no byte |
| 2 | Sender: VD text, RAW packet, ACKREQ, DST, same bytes on every repeat, at most 3 transmissions, windows 6/12/18 s | Implemented as `messaging.reliable` defaults (`ack_timeout_s = 6`, window after transmission *n* = *n* x 6 s, `max_attempts = 3`) |
| 3 | Receiver: acknowledge a text addressed to the gateway, result 0 then 1 for a repeat, after 400 ms+, with listen-before-talk, never a broadcast, forward to Telegram once | Implemented (`core/reliable.py` `AckResponder`, `MessageService.inbound`). Stricter than the contract: the receipt passes the **full TX gate** (armed, budgets, G1 channel rules) and is simply not sent if the gate refuses; after 3 refused tries it is dropped (the sender's repeat asks again). No voice fallback |
| 4 | Duplicate key = sender + id + the message's own CRC-16 | Implemented: `in:vd:<src>:<id>:<crc>`; a restarted sender reusing an id for a different text is shown. The Gateway's window is `messaging.dedup_window_s` (10 min) and database-backed, not a 16-entry RAM ring. If the backend does not pass the VD CRC (`RxFrame.text_crc`), a CRC-16 of the payload/text is used: only local consistency matters |
| 5 | Open point: a capability bit that tells a sender the peer acknowledges by packet | **Not defined on the air. The Gateway negotiates locally** (section 2) so that an old peer costs one transmission, not three. If a bit is defined later it becomes one more source ("advertised") of `PeerCaps` |
| 6 | Open point: random initial id | Done on the Gateway side: random id, never reused within 10 minutes, also across a restart (`WireIds`, persisted in `kv`) |
| 7 | Who repeats when the Gateway sends through a DM32 whose firmware has `CONFIG_M17LINK_RELIABLE`? | **Not answered by the document** (the firmware repeats messages composed in its own messenger; whether it also repeats a host-injected packet is not stated). The Gateway therefore treats the DM32 path as `reliable_owner = "none"` (plain SMS) until the firmware session defines it. **Question Q1 to the firmware session** |
| 8 | First wait of 6 s "for the single-Pluto bridge, RX recovery bounds how soon an acknowledgement can be heard" | Kept as the default; **not measured** (PL-16). Do not shorten without a measured end-to-end figure |
| 9 | The SDR must decode VD text and type 6 and hand over source, destination, CRC | **Not available to the Gateway today**: `ModemReceiver`'s frames carry `vd_id` for texts, but not `ackreq`, the VD destination or an ack frame with its result. Hence the receiver role and the receipt path are exercised with the simulator only. **Request R-SDR-1 to the SDR session** |
| 10 | The physical TX path carries SMS 0x05 text only | **Request R-TX-1**: a VD text (RAW 0x00, ACKREQ, DST, gateway-chosen id) and a type 6 ack transmit path in `radio/modem.py` / the Pluto and split-SDR backends. Until then they report `reliable_owner = "none"` |

## 2. Capability negotiation (explicit, visible, local)

`PeerCaps` keeps one record per station in the `kv` table: `acks` = `yes | no | unknown`, `source` = `config | operator |
learned | misses`, `misses`. `GET /api/v1/reliable` lists them with the backend's retry owner and all counters;
`POST /api/v1/reliable/peers/{station}` (admin) sets the operator's word.

| Station is | First message | Repeated? | Becomes |
|---|---|---|---|
| in `ack_capable_stations`, or operator "yes", or learned "yes" | VD text, ACKREQ | up to 3 transmissions, same id | stays "yes" (a learned "yes" with `no_ack_after` consecutive misses falls back to "unknown") |
| unknown, `unknown_peers = "probe"` (default) | VD text, ACKREQ | **never** (a probe) | "yes (learned)" on the first matching receipt; after `no_ack_after` (2) unanswered probes "no (misses)" |
| operator "no", or "no" by misses | plain SMS | never | an operator's "no" is not overruled by a stray receipt |
| unknown, `unknown_peers = "plain"` | plain SMS | never | only an operator can change it |
| any, backend owner "none" | plain SMS | never | |
| broadcast (`@ALL`), text over 80 bytes | plain SMS | never | |

## 3. Retries have exactly one owner

1. The **backend declares** `Capabilities.reliable_owner`: `"gateway"` (it can send a VD text with a gateway-chosen wire id;
   today only the simulator), `"radio"` (firmware repeats) or `"none"` (plain SMS only; Pluto, split SDR and DM32 today).
2. The plan records the owner in the message's evidence at the **first** transmission. If the owner is not "gateway", `retries`
   is false and the Gateway only listens for receipts.
3. Repeats come from **one function**, `MessageService._reliable_pump`, from state TRANSMITTED. It clears the `awaiting` flag
   **before** it queues the repeat (one expired window = one repeat; tested by pumping 25 times), re-checks that the recorded
   owner and the backend's present owner are both "gateway", and respects the message's expiry.
4. `_send` refuses (message FAILED, "not the retry owner") any transmission number above 1 when the owner check fails.
5. A repeat is an ordinary queued message: it passes the TX gate again (armed, budgets, G1: an unknown channel waits), uses
   the same wire id and the same bytes, and is withdrawn if the receipt arrives first (`QUEUED -> ACKNOWLEDGED`, the only extra
   edge of the state machine, reachable only through `acknowledged_wire`).
6. The earlier "retry after a failed transmission" (the radio reported that nothing left) stays separate and does not count as
   an on-air transmission; the on-air count is `evidence.reliable.tx`.
7. A restart never repeats: awaiting messages become `delivery = receipt_unknown`; repeats that were queued are *held* by the
   existing restart rule until an operator releases them. An operator's manual resend gets a **new** wire id.

Tests: `tests/unit/test_reliable_gateway.py` (22), `tests/integration/test_api_reliable.py`.

## 4. Mapping to the contract's delivery states

| Contract (section 3) | Gateway state / `evidence.delivery` |
|---|---|
| QUEUED, SENDING | QUEUED, TRANSMITTING |
| SENT (no receipt expected) | TRANSMITTED / `not_applicable` |
| AWAITING | TRANSMITTED / `awaiting_receipt` (and `retry_due` while a repeat is queued) |
| DELIVERED (ok or duplicate; never "read") | ACKNOWLEDGED / `receipt_received` (`ack_result` 0 or 1) |
| REJECTED | FAILED / `rejected` (never repeated) |
| UNKNOWN (a late receipt still counts) | TRANSMITTED / `receipt_missing`; a late matching receipt turns it ACKNOWLEDGED |
| EXPIRED | EXPIRED |

A Bot API acceptance or a transmission alone is never "delivered". Telegram's outcome hook fires on the first transmission and
on ACKNOWLEDGED/FAILED, not on `receipt_missing` (a state-less note): this is a known limit (K29).

## 5. Open requests

* Firmware session: Q1 (who repeats a host-injected packet); whether F7 (immediate receipt without PTT) applies to packets
  from the host.
* SDR session: R-SDR-1 (decode VD ack results, ACKREQ and VD DST, hand them over).
* Modem/backends (Gateway owner): R-TX-1 (VD text and ack transmit path), then set `reliable_owner = "gateway"` for that
  backend only after a hardware step is approved by the owner.

## 6. Physical backends: exact interfaces and ownership (Round 8)

Labels: HOST / SIMULATION / SYNTHETIC. Nothing here was exercised on a radio or an SDR.

### 6.1 Who owns what

| Backend | `reliable_owner` | Condition | Fallback |
|---|---|---|---|
| Simulator | `gateway` | always | n/a |
| Pluto, split SDR | `gateway` | ALL of: `messaging.reliable.allow_physical` (default false), TX open, receiver hands over VD receipts (R-SDR-1) | `none`: plain SMS, `delivery = "unsupported"` with the reason |
| DM32 serial | `none` | firmware has no "radio repeats host packets" capability (Q1); its own SDK receipts already give ACKNOWLEDGED | plain SMS |

`Capabilities.reliable_reason` carries the human reason and is shown in `GET /api/v1/reliable` (`owner_reason`, `backend`,
`allow_physical`). A message that cannot use the exchange is stored with `evidence.delivery = "unsupported"`.
Reliable delivery is never reported without a real matching receipt (sender, wire id and destination all match).

### 6.2 R-TX-1 (Gateway, done on the Gateway side)

* `radio.modem.vd_raw(frame: TxFrame) -> bytes | None`: VD text (`vd_id`, `DST`, `ACKREQ`) or a type-6 receipt whose id is
  `(vd_id ^ 0x8000) or 1`. Returns `None` for a plain SMS. Raises `ValueError` for a broadcast destination or a receipt
  without the id it acknowledges (nothing keys in that case).
* `M17Modulator.vd_baseband(frame)` and `M17Modulator.frame_baseband(frame)` produce the IQ; Pluto and split-SDR
  `transmit(TxFrame)` accept `kind="text"` and `kind="ack"`.
* The real SDR decoder reads the Gateway's VD text back (test `tests/integration/test_reliable_air.py`, SYNTHETIC channel).

### 6.3 R-SDR-1 (answered by PR #48, merged into develop) — Round 9

PR #48 (`feature/sdr-reliable-interop`, SDR contract v1.4) adds the receive side. The Gateway uses it by feature detection on the
`Decoder` signature (`ModemReceiver` forwards `**decoder_kw`, so its own signature has no `on_ack`):

```
Decoder(..., on_ack: Callable[[AckReport], None] | None, vd_repeats: "suppress" | "report")
AckReport: src, dst, vd_dst, wire_id, acked_id, result (0 ok, 1 duplicate, 2 rejected), crc, duplicate, level_dbfs, id, t_wall, kind
Message:   + vd_crc, vd_dst, vd_repeat
modem event "ack"; to_rx_frame_kwargs maps the VD DST to vd_dst
```

* `vd_repeats="report"` is requested only when `messaging.reliable.enabled` AND `allow_physical`; a repeat of a text arrives with
  `vd_repeat=True` and the Gateway re-acknowledges it without delivering it twice (result 1).
* The SDR is not a retry owner. The Gateway matches an ACK on sender, destination (`vd_dst`), wire id and CRC; duplicate, late,
  wrong-station and unknown-id receipts never change a message.
* Tests: `tests/integration/test_reliable_sdr_real.py` (6) run against the real SDR when it has `on_ack` (SYNTHETIC channel) and
  skip otherwise; `test_reliable_air.py` and `test_reliable_adapters.py` switch from doubles to the real interface.
* Status: PR #48 is merged into develop (checked 2026-12-19); the tests run against it. Against an older SDR the physical SDR paths stay `none` (plain SMS, `delivery = unsupported`).

### 6.4 Q1 (firmware owner; PR #45, NOT merged, HARDWARE_UNVERIFIED)

PR #45 defines capability bit 12 RELIABLE (KISS_INTERFACE 2.6): the radio repeats only its own messenger's messages; a host packet
is aired once and never repeated, so the host owns the retries; while a gateway-role host is attached the radio shows but does not
acknowledge texts, so the host owns the receipt. The Gateway DM32 stays `reliable_owner = none` even when bit 12 is reported:
the Phase 10 SDK `compose_and_submit` cannot set a host wire id, so the DM32 path cannot drive the exchange. The DM32 management
view reports bit 12 as "reported, not used".

### 6.5 Scheduling deviation

Priorities (lower first): 0 operator test, 3 receipts, 4 voice (was 7), 5 messages. Session 4 asked for "voice highest";
short receipts go first so a pending acknowledgment is not starved by a long voice message. The Gateway sends no position
reports over RF, so GPS coverage is for inbound locations only.
