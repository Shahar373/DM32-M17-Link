<!-- SPDX-License-Identifier: MIT -->
# Reliable addressed messaging: acknowledgement packets and bounded retries

**Contract version 1.1 (experimental; 1.1 adds section 8.4 and KISS capability bit 12).** Status: designed and implemented behind `CONFIG_M17LINK_RELIABLE` (off by default, in no
shipped profile), host-tested in simulation. **Not verified on a radio, not tested over the air.** Labels in this document:
SIMULATION (the unit test `tests/unit/test_m17l_reliable.c`), BUILD (C-SKY image measurements), SOURCE REVIEW.

Architecture (decided, unchanged): single-frequency half-duplex, listen before talk, addressed messages, delivery
acknowledgements, bounded retries, duplicate suppression. Full duplex is out of scope.

## 1. Audit of what exists today (SOURCE REVIEW of `develop`)

| Item | Finding |
|---|---|
| VD message (`M17LINK_VD.md` §1) | `flags` bit 0 `ACKREQ`, bit 1 `DST`; `id` u16 chosen by the sender; type 6 `ack` = `acked_id:u16 result:u8` (0 ok, 1 duplicate, 2 rejected). The wire format already carries everything needed: **this contract changes no byte of VD v1** |
| Who asks | `m17l_msgr.c` `send_new`: ACKREQ is set when "Ask for receipts" is on (default on) and the destination is a station. A broadcast never asks. Texts over 80 bytes go as plain M17 SMS (0x05): no id, no receipt |
| Who answers | `handle()`: only when "Send receipts" is on (default off). The acknowledgement is **queued as stream data and leaves with that radio's next 1600 voice transmission** (`vpush`), so a user has to press PTT. The same code answered an ACKREQ on a broadcast |
| Acknowledgement matching | `e->wire_id == acked` and `peer == src` **or `peer == BROADCAST`**; a "rejected" result is ignored; a late acknowledgement counts only while the state is not FAILED |
| States | QUEUED, SENDING, SENT, DELIVERED, FAILED. A packet whose result never comes ends FAILED/`no_result` after 15 s. No retry: "failed sends are resent only on the operator's ask" |
| Message ids | `next_wire` starts at 1 at every power-up (the save image keeps it, but the store is simulated) and wraps at 65,535 |
| Duplicate filter | `m17l_vd_rx`: (source, id, type) seen in the last 10 min, **16 entries in one ring shared by every VD type**. Reports, receipts and link-test frames evict texts: a station reporting its position every 15 s pushes a text out of the table in four minutes; and a restarted sender that reuses id 1 for a new text is dropped as a repeat |
| Scheduler | One packet slot in the radio core (`ops.send_packet` returns 0 with `SLOT_BUSY`), the radio's own CSMA (up to 5 s, then result "busy"), TOT. Position reports (`CONFIG_M17LINK_POSREP`) use the same slot and the same token path |
| Python SDK (`messenger.py`) | Host side; it already decodes acknowledgement packets and matches by id and peer; a receipt "rides back on the peer's voice" in its simulator |
| Laboratory bridge | Uses plain M17 SMS to `@ALL`: no id, no acknowledgement, nothing to retry |

Defects found by the audit and closed by this contract (only with the switch on): (1) acknowledgements need a PTT;
(2) acknowledgements for broadcasts; (3) the broadcast peer matches any acknowledgement; (4) rejected is ignored;
(5) a shared 16-entry filter that reports can flush; (6) id reuse after a restart is dropped; (7) no states for
"waiting for the acknowledgement", "delivery unknown", "expired".

## 2. Mechanism

1. **Sender.** A text to one station by packet, with a receipt asked for, is sent as a VD text (RAW packet, `ACKREQ`, `DST`)
   exactly as today. After the radio reports it sent, the state is `AWAITING` and a deadline runs. No acknowledgement by the
   deadline: send the **same bytes** again (same id). At most `M17L_REL_MAX_TRIES` = 3 transmissions. Then `UNKNOWN`.
2. **Receiver.** A VD message addressed to this radio's own address (not a broadcast, not someone else's) that asks for a
   receipt, with "Send receipts" on, schedules an acknowledgement and sends it **as an independent M17 packet** (VD type 6,
   `DST` = the sender) after `M17L_REL_ACK_DELAY_MS` (400 ms + id mod 4 x 100 ms), through the same radio checks as every other
   packet (listen before talk, TX inhibit, TOT, TX guard). **No PTT is needed.**
3. **Repeat.** A repeated message (the acknowledgement was lost) is not shown again but **is acknowledged again** (result 1,
   duplicate). Pending acknowledgements for the same (station, id) are coalesced.
4. **Old behavior kept as the fallback.** If the radio refuses the acknowledgement packet three times, it is queued once on
   the operator's next 1600 voice transmission, as today.

Nothing about the wire is new, so a radio without this switch understands everything: it dedups the retries by
(source, id, type), shows a text once, and understands an acknowledgement packet (it matches it exactly like the one
that rides on voice). What an old *receiver* does not do is acknowledge by packet; it ends `UNKNOWN` after three tries on the sender.

## 3. Delivery states (sent messages)

| State | Meaning | Leaves it when |
|---|---|---|
| `QUEUED` | not yet on air: waits for the next PTT (voice route) or for a busy channel/slot to clear (packet route, `due_ms` set) | on air, or `EXPIRED` |
| `SENDING` | handed to the radio, result not yet known | the radio reports sent / not sent |
| `SENT` | on air, and no acknowledgement is expected (broadcast, plain SMS, voice route) | terminal |
| `AWAITING` | on air, acknowledgement requested, a retry or a verdict is scheduled | acknowledgement, retry, or `UNKNOWN` |
| `DELIVERED` | the addressed station's acknowledgement (ok or duplicate) arrived. Never "read" | terminal |
| `REJECTED` | the station answered result 2 | terminal; never retried |
| `UNKNOWN` | on air up to the limit, or the radio gave no result; no acknowledgement. **A late acknowledgement still turns it DELIVERED.** Nothing is sent again by itself | acknowledgement, or manual resend |
| `EXPIRED` | never got on air within the bounded wait (busy channel or slot) | manual resend |
| `FAILED` (kept) | the radio refused it for a reason waiting does not cure (no identity, inhibit, too long) | manual resend |

`sent -> awaiting` is the "Sent" and "Awaiting acknowledgement" pair the operator sees: the UI maps `AWAITING` to the
existing "sent, receipt not yet received" text. Saved images store `AWAITING` as `SENT` and the rest as `FAILED`; a restart
never resends anything.

## 4. Duplicate suppression (receiver)

- Filter key: **sender address + message id + type + the message's own CRC-16**, 10 minutes, 16 entries, **texts and statuses
  only** (reports, acknowledgements and link-test frames are idempotent and are not filtered, so they cannot flush a text).
- A retry is byte-identical, so it matches; a restarted sender that reuses id 1 for a *different* text does not match and is shown.
  The identical text with the same id within 10 minutes after a restart is a repeat to the receiver (it is acknowledged as
  duplicate, so the sender reads DELIVERED, but it is not shown twice). Documented limit; mitigation for a later version: a random
  initial id from a hardware source.
- The table is RAM: a receiver restart forgets it, so a retry that arrives after the receiver's restart is shown once (not twice).
- An already received message is **never shown twice**; an acknowledgement for it can be sent as often as the sender asks (at most
  once per retry, bounded by 3 retries).

## 5. Normative timing and bounds

| Constant | Value | Meaning |
|---|---|---|
| `M17L_REL_MAX_TRIES` | 3 | on-air transmissions per message (first + 2 retries) |
| `M17L_REL_ACK_WAIT_MS` | 6000 | after attempt *n* the acknowledgement may take *n* x 6 s (6, 12, 18 s) |
| `M17L_REL_DEFER_MS` / `MAX_DEFERS` | 2000 / 30 | a busy channel or slot: try again after 2 s, at most 30 times per message |
| `M17L_REL_EXPIRE_MS` | 90,000 | a message not on air after 90 s is `EXPIRED` |
| `M17L_REL_ACK_DELAY_MS` | 400 (+0..300) | the peer turns the radio round before the acknowledgement |
| `M17L_REL_ACKQ` | 4 | acknowledgements waiting to go out; more are dropped (the sender's retry asks again) |
| `M17L_REL_ACK_TRIES` | 3 | packet attempts per acknowledgement, then the voice route |
| worst case, one message | about 36 s of waiting after the last transmission started, 3 packets, then `UNKNOWN` |

## 6. Coordination with GPS reports, voice and channel occupancy

Priority (highest first): an acknowledgement; a message's first transmission and retries; an automatic position report; a manual
position report. The radio core has one packet slot, so:

- `m17l_msgr_reliable_busy()` is true while an acknowledgement is pending or in flight, a message is not yet on air, or a
  message waits for its **first** acknowledgement. The position-report scheduler treats it as "radio not free" (`posrep_tx_ok`):
  the report waits (it is not dropped and does not count as a failure); the GPS rules still apply when it runs.
- A report in the slot makes a message or acknowledgement see `SLOT_BUSY`: that is a deferral, not an attempt (§5).
- Position reports never wait for a retry's later windows (only the first acknowledgement window), so a lost acknowledgement
  delays GPS by at most about 6 s, not by the whole retry cycle.
- The operator's own 1600 voice transmission has priority over everything: `tx_ok` already excludes it; acknowledgement and
  message packets are refused by the radio during it and deferred.
- Listen before talk is the radio's own CSMA; nothing here transmits without it.

## 7. Backward compatibility

- `M17L_RELIABLE=0` (every shipped profile): the compiled code, states, filter and behavior are the existing ones.
- Plain SMS and broadcast: unchanged, never acknowledged, never retried (the laboratory bridge's `@ALL` SMS is untouched).
- On the air nothing is new; see §2. The cost with an old peer that does not acknowledge: two extra transmissions of the same
  text before `UNKNOWN` (so the operator can choose "Ask for receipts" off for such peers).

## 8. Integration contract for the Gateway and SDR sessions (version 1.0)

**Gateway (sender role).** To send a reliable message to station S: a VD text, `ACKREQ`, `DST = S`, a 16-bit id that does not repeat
within the last 10 minutes, as a RAW packet (type 0x00) through the radio or its own modem. Keep the bytes identical for retries.
Listen for VD type 6 from S with `DST = gateway address` and `acked_id = id`; ignore any other sender or id. Apply §3 and §5
(you may use the same constants). A broadcast or a Telegram `@ALL` message stays plain SMS with no state beyond "sent".
**Gateway (receiver role).** A VD text addressed to the gateway's own address with `ACKREQ` is acknowledged once per received copy
(result 0 first time, 1 for a repeat), after 400 ms or more, after listen before talk; the text is forwarded to Telegram once
(filter §4). Never acknowledge a broadcast. This is a change to the gateway's behavior: it belongs to the Gateway session.
**SDR session (receive-only).** Must decode VD text and VD ack packets (RAW 0x00) and hand them to the gateway with the source
address, the destination (LSF or VD `DST`) and the message CRC so the gateway can apply §4; it never transmits. For the
single-Pluto bridge, RX recovery time after a transmission bounds how soon an acknowledgement can be heard: use 6 s as the first wait
and do not shorten it without a measured end-to-end figure.
### 8.4 Who repeats and who acknowledges when a Gateway uses a radio (answer to Gateway question Q1; contract 1.1)

One owner per message, always. The firmware's rule, in terms of what the radio sees:

| Case | Owner | Why |
|---|---|---|
| A message composed in the radio's own messenger (Messages screen) | The radio: retries and delivery states of §3/§5 | It is in the messenger's sent table |
| A packet the host sends over KISS (a Gateway message, VD text or ack) | The host | The radio airs it **once**, through the same TX gate, and never repeats it: it is not in the sent table, so no timer exists for it. The host reads the result (`last_result`) as for any packet |
| A receipt for a text addressed to the radio's own station, no host attached or a host without the gateway role | The radio | §4 and §5 as before |
| The same text, a host that declared the gateway role (GET_INFO argument, KISS_INTERFACE 2.4) is attached | The host | The radio shows the text (inbox, banner) but sends **no** receipt (`rel.ack_host_owned` counts them); the Gateway acknowledges it and forwards it once. In `m17link-fp3-full` only while the host is heard: after 12 s without a valid frame from it the radio acknowledges again |

The Gateway therefore sets `reliable_owner = "gateway"` for a DM32 path whose GET_INFO shows capability **RELIABLE** (bit 12,
KISS_INTERFACE 2.6) and the radio will not repeat what the Gateway sends. Without the bit the radio has no reliable
messaging, and a host that wants repeats owns them as well. The bit says nothing about the *peer* (it is not on the air): the open
point below, a capability of the far station, stays open. Receipt timing for a host packet is the Gateway's: the radio adds
no hold-back (the 400 ms of §5 is the Gateway's own wait; the radio's `F7` limit, that a voice-carried receipt leaves with the next
voice transmission, applies only to the VD-in-voice route, which a host packet does not use).

**Not yet defined** (open points): an on-air capability bit telling a sender that the peer acknowledges by packet; a random initial id;
persistent ids; acknowledging long texts (needs a VD fragment or a different carrier).

## 9. Test matrix (SIMULATION, `tests/unit/test_m17l_reliable.c`, 86 checks, ASan/UBSan, -Werror)

| Scenario | Covered |
|---|---|
| Successful delivery, no PTT, nothing further sent | yes |
| Lost acknowledgement (retry, re-acknowledged, shown once) | yes |
| Lost original message | yes |
| Duplicate packet delivered twice at once; again after 2 min | yes |
| Wrong sender, wrong message id, acknowledgement for another station, then the real one | yes |
| Delayed acknowledgement: bounded to 3 transmissions, `UNKNOWN`, late acknowledgement turns `DELIVERED`, nothing resent | yes |
| Busy channel: deferral, release; channel never clears (`EXPIRED`, nothing on air); busy reported as a result; acknowledgement waits for a busy channel | yes |
| GPS report occupying the slot at the same moment as a message / as an acknowledgement | yes |
| Reboot of sender (id reuse, different text; same text), reboot of receiver, 16-bit id wrap | yes |
| Broadcast and plain SMS never acknowledged or retried; a foreign broadcast with ACKREQ; a message for someone else | yes |
| Receipts off at the peer; rejected; acknowledgement queue bound; acknowledgement fallback to voice; no identity; voice route unchanged; save image | yes |

## 10. Cost and how to build it (BUILD, C-SKY images, GCC from the project toolchain; not measured on a radio)

Switch: `CONFIG_M17LINK_RELIABLE=y` (overlay 1650, default off). It is **in no shipped profile and not in `m17link-preview-next`**; the
experimental profile is `m17link-preview-reliable` (= `m17link-preview-next` + the switch):

```bash
firmware/scripts/build_profiles.sh m17link-preview-reliable
```

| Image (develop with PR #37) | Flash (B) | Static RAM (B) | Free stack, least per task |
|---|---|---|---|
| `m17link-preview-next`, overlay 1650 not applied (RC2-next checkpoint) | 703,808 | 176,032 | ui 640, input 396, dmrrf 436, host 1,228, radio 716 |
| `m17link-preview-next`, overlay 1650 applied, switch off | 703,820 (+12) | 176,032 (+0) | identical |
| `m17link-preview-reliable` (switch on) | 706,120 (+2,300 over next) | 176,688 (+656 over next) | **identical in every task** |
| `m17link-preview` (RC1 configuration), overlay applied | 697,412 (+8 over 697,404) | 175,888 (+0) | identical |

- The +8 / +12 bytes with the switch off are the three Hebrew strings of overlay 1650 in `he.po`; the C code is compiled out
  (`M17L_RELIABLE=0`). RC1 itself (source `1579c0e`) is not touched. The RC2-next checkpoint stays reproducible from its own commit.
- RAM (+656 B in total): the larger sent/received entries (a retry deadline per message), a 224 B packet scratch, the
  acknowledgement queue and the counters (the split was not measured separately). The scratch is in the messenger, not on the stack: the retry pump runs from the
  poll, deep in the UI task, and a frame of that size on the stack had cut the UI task's free stack from 640 to 464 B, below its
  floor of 608 B. The stack gate was not changed; `m17link-preview-reliable` got the same floors as `m17link-preview-next`.
- `stack_gate` passes for `m17link-preview`, `-next` and `-reliable`; preview preflight (against Lean) passes.
- Host tests: `tests/unit/test_m17l_reliable.c` (86 checks) and `test_m17l_apps_reliable.c` (19 checks, GPS reports against messages
  and acknowledgements in the apps service), both under ASan/UBSan with `-Werror`, plus the whole ctest suite (19/19).

## 11. The owner's repeat policy (2026-12-23, `m17link-fp3-full` only)

Switch: `M17L_REL_POLICY`, on where reliable messaging and HD transmission are both built in. Every other profile keeps sections 2 to 10 as they are.
Evidence: HOST and SIMULATION (`tests/unit/test_m17l_reliable.c`, `test_m17l_settings.c`, `tests/fp3/test_two_radios.py`).

| Rule | How |
|---|---|
| Configurable | *Sharing and receipts* > *Ask for receipts*: off, ON x1, ON x2 or ON x3. Kept over a restart. Older kept settings read as 3 |
| At most three transmissions in all | the first one included |
| Same message | every repeat carries the first one's id, so the receiver shows it once |
| Ends at once | when the receipt arrives |
| Repeats also end on | Abort or disarm from a computer, the end of its session, a channel change, TX inhibit, *Stop sending* |
| Unknown radio result | never repeated |

**Two different unknowns.** *No receipt*: the radio reported each transmission as done, and the other station did not answer. *No result from the radio*
(`NO_RESULT`): the radio did not say whether it transmitted. The screen and the reason token differ, and only the first can come after repeats.

**What we decided where the policy leaves room; the owner may choose otherwise:**
- A computer's Abort, disarm or lost session ends the *repeats* of the radio's own messages. A message the operator has just written, not on air yet, still goes out.
  *Stop sending* and TX inhibit end that one too.
- The radio never repeats a packet that a computer sent. A computer that wants repeats does them itself, within the same rules
  ([host contract](../fp3/HOST_CONTRACT.md)).
- HD DATA has its own receipts and repeats, and its own setting *Send HD receipts*, which is off after every start.
