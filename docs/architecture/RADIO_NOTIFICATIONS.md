<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Radio notifications (Session 3, UI-9)

How the DM32 tells the operator that something happened without a key press. It uses RadioFoundry's existing
mechanisms only: the toast (one line along the bottom, a few seconds), the banner (calls and alarms), the status
strip, the message tone (Settings > Sound > Message tone) and the backlight wake. There is no new mechanism.

## Events

| Event | Notice | Source | Since |
|---|---|---|---|
| M17 voice+data message received | toast "Message from CALL", Home's message line turns green ("1 new message") | `ui_m17a_tick` | Session 2 |
| M17 SMS received (standard M17, other radios and apps) | the same toast | `ui_m17a_tick`, `rx_sms` counter | **Session 3** (it was silent, and Home stayed stale until a key) |
| A sent message got the peer's receipt | toast "Delivered to CALL" | the messenger's state DELIVERED | **Session 3** |
| A sent message failed | toast "Not sent to CALL" | state FAILED | **Session 3** |
| The radio refused to send (TX check) | toast "Not sent: the radio refused (Sent > Send again)" | compose path | Session 2 |
| A link test finished | toast "Link test done" | link tester | Session 2 |
| The host asks to transmit | "Host TX?" screen, No focused | `SCR_M17LINK_ASK` | Session 2 / RadioFoundry |
| DMR calls, alerts, emergency, overheat, low battery | RadioFoundry's banners and tones | RadioFoundry | unchanged |

Rules:

- "Delivered" appears only after a receipt. "Sent" is never shown as delivered, and a broadcast (to everyone)
  never shows "delivered", because no receipt comes.
- A notice never transmits and never changes the radio's state.
- Toasts do not stack. A newer one replaces the older, and Sent keeps every state for later review.
- Notices are behind `CONFIG_M17LINK_MENU`. With it off, the radio behaves as before.

## Checked in the simulator

| Script | Result |
|---|---|
| `m17apps:sms,4Z5XYZ,hello wait:300` | toast "Message from 4Z5XYZ", Home "1 new message" |
| `m17apps:msg,N0PEER,hi …` then a quick reply with a receipt asked for | toast "Delivered to N0PEER" after the simulated peer's receipt |
| the same after `m17apps:refuse` | "Not sent: the radio refused (Sent > Send again)", with no second notice |

## Not done (proposals)

| Proposal | Why not now |
|---|---|
| Message preview in the toast ("4X1ABC: בדרך") | a toast is one line. A Hebrew preview there needs the bidi line layout in the toast path. A small follow-up |
| A distinct tone for M17 messages | RadioFoundry's message tone is shared with DMR. A new tone needs a beep definition upstream |
| Wake the backlight on an M17 message | uses `ui_app_take_wake`, which is RadioFoundry's for banners. Needs agreement on when a message should wake the screen at night |
| LED blink for unread messages | the LED is driven by the radio task. A request to Session 2 / RadioFoundry |

## Notification center (Session 3 cycle 2, overlay 0205, `CONFIG_M17LINK_NOTICES`)

A list of recent events in Messages > Notifications. It is on in experimental and off in daily. It adds no backend
state: every line comes from something the UI already sees.

| Event | Line | Pop-up (toast) | Source |
|---|---|---|---|
| Incoming message (packet, SMS, voice+data) | "Message from CALL" | yes | `ui_m17a_tick`, as before |
| Unread count | "Notifications 3 new" on the Messages row; Home's message line | — | the list's new count, the messenger's `unread` |
| Delivery confirmation | "Delivered to CALL" | yes | the messenger's DELIVERED state, which is set only by the peer's receipt |
| Failed message | "Not sent to CALL" (warning color) | yes | state FAILED |
| Low battery | "Battery low" | no: RadioFoundry's own banner does that | `ui_st.battery_pct` at or below `low_batt_pct`, with 5 % hysteresis |
| Host connection | "Computer connected" / "disconnected" | yes | `ui_svc_m17link().session` |
| Transfer activity | "Computer transfer started" / "ended" | no: the TX screen shows it | Session 2's `radio_m17_host_stream_busy()` (overlay 0101) |
| Radio busy | the list's live line: "Radio: transmitting / receiving / idle. Computer: linked, transfer with N frames waiting." | — | `radio_view_t.state`, `radio_m17_host_stream_queued()` |

Rules:

- **Non-blocking:** a line is added in the UI tick, and no screen is pushed. A toast never takes focus.
- **No duplicates:** the same event from the same station within 10 s adds to the existing line ("2x") and does not
  make a new one.
- **Bounded:** 8 lines, newest first. The oldest is dropped. Static RAM: about 130 B.
- **Presentation setting:** Messages > Sharing and receipts > Notifications: "Pop-up and list" (default) or "List
  only". In RAM until persistence exists (S2-9).
- OK on a message, delivery or failure line opens Messages. The last row, "Clear the list", empties it.
- A line never transmits and never changes the radio's state. "Delivered" needs a receipt, as everywhere.
