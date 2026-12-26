<!-- SPDX-License-Identifier: MIT -->
# Gateway operations (S4, FP3.1 Phase B)

Everything here is **HOST / SIMULATION**. Nothing was run on a radio, a Raspberry Pi, a phone or real Telegram.

## Views

| View | What it shows |
|---|---|
| Normal (default) | Hebrew only. קשר, הודעות, מיקום, הגדרות. |
| Advanced (הגדרות → תצוגה) | every page, the language switch, engineering details |

## `GET /api/v1/operations` (viewer, read only)

Both radios, the role (`fp31.role`), the mode (`fp31.linkmode`), `tx_refusal` (a stable code or `null`), position freshness, pending,
held and unknown deliveries, and the PTT priority statement. An unknown value is `unknown` or `null`.

## Consent, expiry, cancellation, deduplication (the base for delayed delivery)

| Rule | Where |
|---|---|
| A station blocked (`allow_tx` off) is refused when queuing **and again before sending** (text, voice); HD DATA and live voice refuse it too | `stations.tx_allowed` |
| Waiting items expire (`expires_at`, absolute) and are not sent late | `messages.process`, `voice.process` |
| Cancel is possible while waiting; a transmission under way ends by what the radio says | `cancel` |
| Same request or Telegram update queued once | `dedup_key` |
| `DELIVERY_UNKNOWN` is never sent again by the program | unchanged |
| Held after a restart or a lease: sent only after an explicit release | unchanged, extended to the lease |

FP3.1 adds **no** presence-triggered delivery (C14: FP3.3).

## Compatibility limitations

- No database migration (schema 7). The lease adds one `kv` row; rolling back the gateway while a lease is open would let the old
  program open the port.
- A browser that used the English interface before now sees Hebrew until the advanced view is chosen.
- Anything that parsed the English text of Telegram replies must be updated; codes and the Web API did not change.
- The FP3 radio does not report bits 20–22; role is `unknown` when the radio does not report it, never guessed.
- `link_mode.requested` is what a voice transmission would use; `effective` is `unknown` except during live voice.
- A queued Telegram message is not re-checked against `allowed_users` (the queue stores the chat, not the user). Removing a user
  needs a restart, after which queued messages are held by default (`hold_queued_after_restart`).
- Programs that do not take the port lock (external flash tools, Studio's own serial views) are not stopped by a lease.
- **PTT:** the data line is the PTT line. Nothing promises that the operator's PTT stops a computer transmission at once.

## Hardware acceptance checklist (all NOT TESTED)

The gates are in [HARDWARE_ACCEPTANCE.md](../HARDWARE_ACCEPTANCE.md); no transmission without the owner's authorization for that stage.

- [ ] HW-G1 open/close 50 times, reboot with the cable in: never keys
- [ ] HW-G2 which lines move PTT on this cable
- [ ] HW-G3, HW-G4 operator PTT while waiting and during a host transmission, with timing
- [ ] HW-G5 to HW-G9 interrupted job, USB pull, reconnect, gateway kill, stop states
- [ ] Lease: release with the radio idle; the flash or CPS tool gets the port; resume; nothing queued is sent
- [ ] Lease: release refused while the radio does not confirm the stop
- [ ] `/operations` role against the radio's screen in HANDHELD, GATEWAY and PC/TERMINAL
- [ ] Hebrew and mixed lines on the phone used in the car, portrait and landscape
- [ ] Tailscale over LTE: drop and recover; queued Telegram items go once, uncertain ones stay uncertain
