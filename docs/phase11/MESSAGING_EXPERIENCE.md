<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Phase 11.5: messaging experience on the radio

Status: IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED, SIMULATION_VERIFIED. Not HARDWARE_VERIFIED: nothing was flashed
and nothing was transmitted.

Switch: `CONFIG_M17LINK_MSG_UX` (overlay `0305-m17link-messaging-experience.patch`). It needs `CONFIG_M17LINK_INPUT`
and `CONFIG_M17LINK_APPS`. Integration and experimental turn it on; daily, c1a, c1a-ramfft, msg-long and
daily-rx-only do not. With the switch off, the build is the Phase 10 behavior (tested: `m17lInputTestNoUx`).

## What the operator gets

| Feature | Where | Behavior |
|---|---|---|
| Conversations | Messages > Conversations (first row after the inbox) | one row per station, newest first; "CALL: [Me: ]preview" and "N new", the status of my last message, or its age |
| Thread | OK on a conversation | Reply, Quick reply, then the messages with that station, oldest first; mine start with "Me: " and show their status |
| Reply / Quick reply | thread rows 1 and 2 | Write, addressed to that station; Quick reply opens Write with the reply's text |
| Inboxes | unchanged | the M17 inbox, Sent, the DMR inbox and "All messages" stay as they were; conversations are another view of the same stores |
| Message details | read screen | the size in bytes, whether a receipt was asked for and what is known about it, and why "delivery unknown" appears |
| Delete | read screen | two selects; the armed delete resets on every visit |
| Draft | Write | RAM only; the text follows typing; Write opens with it again for the same station; "Discard message" takes two selects; a successful send clears it |
| Quick replies | Messages > Quick reply, # on a reply | add (copy a built-in one), edit, move up, move to the top, delete and restore; the action screen shows the text and "N/24 bytes"; Delete and Restore take two selects |
| Notifications | Messages > Notifications | a repeat of the same event within 10 s is one line counted "2x" (no duplicate line, no second pop-up) |

The quick-reply store is unchanged: the same 8 slots of 24 bytes and the same stable ids. QR_GET and QR_SET (Phase 9)
read and write it as before. The Phase 11 change is two confirmations in the UI, not a format change.

## Status vocabulary

Only states the radio can prove. `M17L_MSG_DELIVERED` is set only when the station's receipt (an ACK with the
message's id) comes back.

| Shown | Condition | Source |
|---|---|---|
| waits for PTT | queued for the next 1600 voice transmission | `M17L_MSG_QUEUED` |
| sending | the radio accepted the packet | `M17L_MSG_SENDING` |
| sent | aired; no receipt asked for (broadcast, long SMS, or receipts off) | `M17L_MSG_SENT` without `F_ACKREQ` |
| awaiting receipt | aired, receipt asked for, under 2 minutes ago | `M17L_MSG_SENT`, `F_ACKREQ`, age < `M17A_RECEIPT_WAIT_MS` |
| delivery unknown | aired, receipt asked for, none after 2 minutes | same, age >= 120,000 ms |
| delivered | the station's receipt came back | `M17L_MSG_DELIVERED` |
| not sent | the radio refused it (TX check, no M17 channel or callsign) | `M17L_MSG_FAILED` |

Rules:
- "delivered" never appears without a receipt.
- "delivery unknown" is a display state, not a stored one. It needs no RAM, and a late receipt still turns it into
  "delivered".
- Nothing is sent again by itself. Only the operator's Send again on the read screen resends. The test counts the
  copies in Sent after "delivery unknown": exactly 1.
- A message to everyone never asks for a receipt and never reads "delivered".

The 2-minute wait is a UI constant (`M17A_RECEIPT_WAIT_MS`), not a protocol value. A receipt rides on the station's
next own transmission, so it can come late. Whether 2 minutes is right on the air is a hardware question.

## Bugs found and fixed

| Bug | Found by | Fix | Regression test |
|---|---|---|---|
| A delete selected once, then left, deleted on the next visit's first select | "delete twice" flow | `rd_enter()` resets the armed delete | `m17lInputTest` "delete once" / "delete twice" |
| The Discard confirmation stayed armed across Write visits | "draft discard" flow | `compose_open()` resets it | `m17lInputTest` draft flows |
| Conversations sorted by age: wrong when the clock is behind a stamp (and at the 32-bit wrap) | conversation flows in the simulator | `cv_newer()`: signed difference of the two stamps | conversation flows with the clock carried over (`conv_flow`) |

## Memory and stack

| Measure | MSG_UX off | MSG_UX on (integration) |
|---|---|---|
| Flash | 747,340 B | 750,716 B (+3,376 B) |
| RAM | 184,032 B | 184,192 B (+160 B) |
| UI stack free | 392 B | 392 B |

The 160 B of RAM: the draft (`d_text` 81 B, `d_dst` 8 B), the conversation and thread row indexes (`cv_row`,
`th_row`, 20 B each), the thread's station (`th_peer` 8 B), the armed delete (`rd_delete_ok` 4 B), and one-byte
counts and flags, plus alignment. All of it is static; nothing is allocated at run time.

## Tests

`make run-m17l-input` in `tests/host` builds `m17lInputTest` four ways and runs each one:

| Build | Checks | Failed |
|---|---|---|
| D (home 4), MSG_UX on | 172 | 0 |
| E (home 5), MSG_UX on | 174 | 0 |
| MSG_UX off | 129 | 0 |
| keypad layout B | 172 | 0 |

The conversation flows cover: the reply to N0PEER reads "delivered" in the thread; the reply to 4X1ABC reads
"awaiting receipt", then "delivery unknown" after 121 s; there is one copy in Sent; delete needs two selects; draft
restore and discard; quick-reply restore needs two selects and asks again on the next visit; and the notifications
merge ("2x").

## Not done

- Per-conversation unread counts in the Home screen (Home shows the total).
- Searching or filtering conversations.
- Persisting drafts or conversations across power-off. The draft is RAM only by design (no flash writes in this
  phase; see SETTINGS_PERSISTENCE.md).
