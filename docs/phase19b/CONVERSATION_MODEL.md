<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.1: conversation model

Status: implemented. Evidence: HOST (`tests/messenger-ui/test_phase19b_conv.c`, 72 checks in three builds) and
SIMULATION (`tools/messenger-simulator/messenger_sim.py flows`, the `19b-*` flows). Not hardware verified.

## Rule

A message belongs to exactly one conversation. The key is `m17l_conv_peer(msg)`:

| Message | Key | Conversation shown as |
|---|---|---|
| Received, addressed to the broadcast address | `M17L_CONV_BCAST` | **Everyone** (each bubble names its sender) |
| Sent to the broadcast address | `M17L_CONV_BCAST` | **Everyone** |
| Received, addressed to this radio or another station | the sender's address | the station (alias or callsign) |
| Sent to a station | the destination's address | the station |
| Received with no source address (peer 0) | `M17L_CONV_UNKNOWN` | **Unknown station**; Reply, Quick reply and Write are not offered |

`m17l_conv_peer()` reads only stored fields (`flags & M17L_MSG_F_BCAST`, `peer`). It never derives a destination.

## What changed from Phase 19A

| Phase 19A | Phase 19B |
|---|---|
| A received broadcast went into the sender's chat (the destination was not stored, K-19A-3). | It goes into Everyone. The sender stays on the bubble and in the list row ("4Z5XYZ: Copy all"). |
| A message with peer 0 was hidden from the Chats. | It is listed in its own conversation, Unknown station. |
| Message information said "To: not recorded" for every received message. | It says "everyone (broadcast)", "this radio", "another station", "one station (direct)" or "not recorded", from the stored class. |

## Channel and route

A conversation is keyed by station address only. The channel, the route (packet, SMS, voice+data) and the time do
not split a conversation. A station that writes on two channels, or once by SMS and once by VD, stays one
conversation (`test_repeated_contact_and_channels`). A station that writes once to this radio and once to everyone has two
conversations, because those are two audiences (`19b-direct-and-bcast-split`).

## Ordering and duplicates

| Case | Behavior | Test |
|---|---|---|
| Stamps known | newest first by the stamp; the 32-bit wrap of the uptime clock is handled | `test_missing_timestamp_and_order` |
| Stamps missing (after a restart) | store order (the store is newest first) | `test_missing_timestamp_and_order`, flow `19b-restart-keeps-dst` |
| Favorites | first, then by time | `test_missing_timestamp_and_order` |
| VD message received twice (same id, same station) | dropped once (the messenger's duplicate window) | `test_duplicates` |
| Standard SMS received twice | kept twice: SMS has no id, so a repeat cannot be told from a second message | `test_duplicates` |
| Deleted alias | the chat falls back to the callsign; nothing is lost | `test_deleted_alias` |

## Local records and the over-air protocol

Nothing in the packet formats, the acknowledgement protocol, channel access or transmit behavior changed. The only
change is local: one byte (`m17l_msg_t.dst`) in existing struct padding and one flag bit in the save image. See
[BROADCAST_HANDLING.md](BROADCAST_HANDLING.md) for the migration.
