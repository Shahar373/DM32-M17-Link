# Phase 19A: conversations (19A.2) and message detail (19A.3)

## Grouping

- **A conversation is everything with one station address (`peer`).**
  - Received messages keep their source address.
  - Sent messages keep their destination.
  - An M17 SMS and an M17Link data message from the same station fall into one conversation. Contact names are
    looked up per address, so a renamed contact does not split a conversation.
- **Broadcast is a conversation of its own: "Everyone".**
  - It holds the messages sent to ALL.
  - It also holds received messages whose source is the broadcast address, if any.
  - Broadcast keeps its rules: no receipts, and the state stays SENT for good (`state-broadcast-stays-sent` flow).
- **A received message's destination is not stored by the Phase 11 store.** A message received as a broadcast
  therefore sits in the sender's conversation, as in Phase 11's Conversations. Recording the destination would change
  the store and its save image (INTEGRATION_REQUESTS.md IR-19A-2).
- **Capacity.** The store holds 12 received and 8 sent messages, so there are at most 20 conversations. A draft to a
  station without messages adds a row only while there is room (`m17l_conv_list` test "draft with no room").

## The list (Chats)

Design B (DESIGN_COMPARISON.md), two lines per conversation:

- **Line 1:**
  - a favorite mark `*`;
  - the contact name, or the callsign, or "Everyone";
  - the callsign in dim text after a contact's name, when it fits;
  - the age of the newest message, or `--` when it has no stamp.
- **Line 2:**
  - "Me: " before my own newest message, or "Draft: " (warning color) before a draft;
  - the preview, cut with an ellipsis;
  - on the other side, either the unread count as a pill, or the state of my newest message as a mark plus a word.
- **Order and focus.** Favorites come first, then newest first. A message without a stamp sorts as the oldest. The
  focus follows its conversation when a new message moves it.
- **The header line** shows the filter, the count, and the unread total. It is shortened if a large font makes it
  too long.
- **Filters** (`0` or menu → Show):
  - All chats;
  - Unread;
  - Not sent or unknown (FAILED and UNCERTAIN);
  - Favorites.
- **Empty states.**
  - With no messages: "No messages yet / # opens the menu: New message".
  - With a filter that matches nothing: "No chats match this filter / 0 shows the next filter".
- **Up to 6 rows fit** at 240x320. A dot at the edge marks more rows above or below.

## The chat

- **Bubbles.** Received messages are on the left and mine on the right. In Hebrew this is mirrored: received on the
  right, mine on the left.
- **Each bubble** shows up to 3 lines (6 for the focused one), then the age, `*` for a favorite, and, for mine, the
  state mark and word.
- **A draft** is the last block, with the state "draft". OK on it opens Write with the draft.
- **Opening a chat marks its received messages read**, on this radio only. The focus starts on the newest message.
- **Under the title:** the callsign after a contact's name, and the number of messages. For Everyone: "To all
  stations, no receipts".

## Message information (19A.3)

The message text comes first, then every field the store holds. A field the store does not keep says so; nothing is
filled in.

| Field | Source | When unknown |
|---|---|---|
| From / To | `peer` and the own callsign (`ops.own`) | received: "To: not recorded" (the store keeps no destination); no own callsign: "no callsign set" |
| Direction | inbox or sent | — |
| Received / Sent | `at_ms` (age) | "time not recorded" (a message loaded from the save image has no stamp) |
| Status (mine) | `m17l_conv_ds`, plus the reason sentence (Phase 12 `why_detail`, unchanged) | — |
| Route | the voice route, M17 SMS, or an M17Link data packet | — |
| Type | text or status | — |
| Reception | not kept by the store | "not recorded" (no RSSI or link quality is invented) |
| Channel | not kept | "not recorded" |
| Size | bytes of the text, plus "end missing" when cut | — |
| Local ID | the messenger's local id | — |
| Favorite | the local state | (line absent) |

- **Scrolling.** The page scrolls by lines in the small font (Up/Down). A dot marks more text. The hint changes to
  "Up/Dn more  OK actions".
- **Text direction.**
  - Each paragraph takes its own direction. Hebrew lines are right-aligned and drawn with the paragraph's level.
  - Labels are dim, and values follow them.
  - In Hebrew the label is on the right and the value to its left, with a gap. The layout check flagged the missing
    gap, and it was fixed.
- **Actions** (OK or `#`), from a chat or from the information page:
  - Reply (for Everyone: "Write to everyone");
  - Quick reply;
  - Message information (from a chat);
  - Send again (only for FAILED or UNCERTAIN);
  - Add to / Remove from favorites;
  - Mark as read / unread (received messages only);
  - Save as a quick reply (refused with a message if the text is too long or the store is full);
  - Chat options;
  - Delete (goes to the confirmation).

## Conversation management (19A.6)

| Action | Where | Confirmation | What changes |
|---|---|---|---|
| Mark chat read / unread | Chat menu (only when the chat has a received message) | no | read marks; unread marks the newest received |
| Mark message read / unread | Message actions | no | `m17l_msgr_mark_read` / `m17l_msgr_mark_unread` |
| Favorite message / chat / quick reply | actions | no (toast) | `cs` (8 + 8 + 8 slots; "Favorites are full: remove one first") |
| Delete message | Message actions → **Confirm** | Cancel first | the message and its favorite mark |
| Delete chat | Chat menu → **Confirm** (states the count, and favorites included) | Cancel first | every message in and out, the chat's favorite, and its draft |
| Clear read messages | Chats menu → **Confirm** (states the count) | Cancel first | read, non-favorite received messages; sent messages stay |
| Delete quick reply | Quick reply preview → **Confirm** | Cancel first | the reply and its favorite mark |
| Search | Chats menu → Search (keypad editor) | — | none (results → message information) |

- **The confirmation screen** lists "Cancel, keep everything" first and focused. A stray OK therefore removes
  nothing (flow `delete-cancel`). The body names the count and ends with "Only on this radio. It cannot be undone."
- **Search** matches text, callsign and contact name. The match ignores ASCII case. Hebrew is matched byte for byte,
  so there is no folding of final letters or niqqud (KNOWN_ISSUES.md).
- **Volatility.** Everything in this table is volatile beyond what the Phase 11 store already keeps. MESSENGER_ARCHITECTURE.md
  has the table, and the UI never claims persistence.
