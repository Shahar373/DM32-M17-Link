<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: Messenger V2 review

Evidence: **SIMULATION** (uiSimPreview, English and Hebrew, SYNTHETIC messages). Not checked on a radio.

Scope: presentation only. No change to the storage contract, nothing made persistent, no new send path.

## Fixes

| Issue | Where | Change | Checked |
|---|---|---|---|
| KI-25.1-4: the Hebrew Everyone row lost the space after the sender ("4Z5XYZ:Copy all") | `m17link_chats.h`, the chats row | in RTL, a Latin prefix advances one character cell, as a Hebrew one does | gallery `chats_he`, `chat-everyone_he`; `he_chats_layout` (`m17a_layout=0`) |
| KI-25.1-5: a Hebrew search result's ellipsis on the wrong side, and the sender lost when the preview was long | `m17link_chats.h`, `sr_item` | the label is the preview alone, cut on the side its text starts; the value is "[Me: ]sender age", fixed | gallery `search_*` |

Both are in shared Messenger V2 code, so `m17link-experimental` gets them too (+20 B).

## Checked, unchanged

| Behavior | Result |
|---|---|
| Sending needs an explicit choice | A message is sent only from the **Send** row of the Write screen. Opening, browsing, quick replies and Back never send (`no_send_editor`, `no_send_qr`, `send-confirm` in the gallery checks `m17a_sends` stays at the fixture's count). |
| Honest delivery states | Queued, sent, delivered (receipt), unknown, failed with its reason, as Phase 19B. The home says "awaiting receipt" and never "delivered" without a receipt (`tests/home-e3`). |
| No automatic send or retry | No timer or event sends. The stress campaign records the send count of every chunk: it only grows when a random walk reaches Send, never otherwise. |
| Mixed direction | Hebrew messages with Latin callsigns and digits keep their order (`chats-long_he`, `chat_he`). |
| Long names and previews | Cut with an ellipsis on the side the text starts. `m17a_layout=0` (no overlap, no text past the screen) on the Chats list in Hebrew. |
| Storage | Volatile, as before: favorites, drafts and the quick-reply order are lost at power off until persistent storage lands. |

## New entry points

The M17 screen opens Chats (row 1), Quick replies (row 3, as a broadcast reply list) and Messages (row 6). The
screens themselves are the existing ones.

## Pictures

Gallery group Messenger: inbox, chats, long names, conversation, Everyone, message information, actions, editor, Write
screen, quick replies, search, delivered, stations heard. Group Errors: a failed message.
