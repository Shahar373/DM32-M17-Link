<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.5: message detail and per-message metadata

Status: the information page (Chats, a message, OK; or message actions, Message information) shows only fields the
store holds. Evidence: SIMULATION (flows `19b-*-info`, `19b-detail-chars`; gallery 05–08, 31–32).

## Fields shown

| Field | Source | When the data is missing |
|---|---|---|
| From / To | `peer` and, for received messages, the destination class (`dst`, BROADCAST_HANDLING.md) | "not recorded"; "no callsign set" for own messages sent without one |
| Direction | inbox or sent list | — |
| Received / Sent, with age | `at_ms` (uptime stamp of this session) | "time not recorded" (after a restart the stamp is 0) |
| Status and its evidence | `m17l_conv_ds()` (MESSAGE_STATES.md of Phase 19A) | — |
| Route | `via`, `M17L_MSG_F_VOICE`, `M17L_MSG_F_SMS`, `M17L_MSG_F_LONG` | — |
| Type | text or status | — |
| Reception | not stored | always "not recorded" |
| Channel | not stored | always "not recorded" |
| Size | text bytes against the store's limit, **and (19B) the number of characters** ("8 bytes of 80, 4 characters") | — |
| End missing | `M17L_MSG_F_CUT` | — |
| Local ID, Favorite | `local`, local state | — |

## Rules kept

- **No range or distance** is derived from anything. The page has no such field.
- **No current RF reading is applied to an old message.** Reception stays "not recorded" because the RSSI of the frame
  that carried the message is not kept; the live S-meter is never copied in.
- **Missing data stays missing**, worded the same way everywhere ("not recorded").

## Design proposal: per-message quality metadata (not implemented)

| Field | Bytes | Captured where | Shown as | Open question |
|---|---|---|---|---|
| RSSI of the carrying frame | 1 (dBm + 160, 0 = none) | the radio core, when the packet's last frame is decoded | "Reception: −97 dBm" | is it available at that point on the DM32? (IR-19A-4, IR-19B-5) |
| Link quality / BER of that frame | 1 (0–254, 255 = none) | the M17 decoder | "Quality: good (BER 1.2 %)" | the decoder exposes it per frame, not per packet |
| Channel index | 2 (0xFFFF = none) | the UI task when the message is stored | "Channel: 12, M17 Net" | the name can change later; store the index only |
| Wall-clock time | 4 + 1 quality | GPS or host time | "Received: 14:32 (GPS)" | the radio has no RTC; Phase 18A has `time_q` |

Cost if all four were added to `m17l_msg_t`: 9 B x 20 = 180 B RAM (the padding cannot hold them), and a save-image
version bump. Recommendation: RSSI only (1 B, possibly in padding next to `dst`), when the radio core can supply it.
Until then nothing is shown that is not stored.
