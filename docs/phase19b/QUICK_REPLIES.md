<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.3: quick replies

Status: implemented on top of the Phase 19A manager (docs/phase19a/QUICK_REPLIES.md). Evidence: HOST
(`tests/messenger-ui/test_phase19b_quick.c`: 74 checks in the default builds, 84 in the long build) and SIMULATION
(flows `19b-quick-*`, gallery screens 20–26). The firmware's default slots are unchanged (they are part of the
quick-sync contract the host SDK reads).

## Operations

| Operation | Where | Result | Sends? |
|---|---|---|---|
| Create | Quick replies, **+ Add a reply** | the keypad editor; saved into the first free slot | no |
| Preview | OK on a reply | full text, size against the limit ("11/24 bytes"), position ("3/8") | no |
| Edit | the Phase 11 change actions (`#` in the list) | the editor on the slot's text | no |
| Use | preview, **Use in a message** | Write with the text and the destination filled in; **Send** there is the only send | no |
| Edit into a message | preview, **Edit it, then send** | the editor on a copy; the slot is unchanged | no |
| Favorite | preview, **Add to favorites** | listed first, marked `*`; kept by stable id across reorders | no |
| Delete | preview, **Delete** | a confirmation first; the favorite mark goes with it | no |
| **Duplicate (new)** | preview, **Duplicate** | a copy in the slot just below; "Copy added below"; refused when all slots are used | no |
| **Move up / Move down (new)** | preview | one place; "Already first" / "Already last" at the ends; the preview follows the reply | no |
| Select | list | the focus; the simulator's `expect:m17a_cv_qrow` reads it | no |

Every flow in the table ends with `expect:m17a_sends=<setup>` (no UI step added a send), including
`19b-quick-use-no-send`.

## Text checks (`m17l_conv_quick_check`)

| Result | When |
|---|---|
| `M17L_QT_OK` | 1..`M17L_MSGR_QUICK_LEN` bytes of valid text |
| `M17L_QT_EMPTY` | empty, or spaces only |
| `M17L_QT_TOO_LONG` | over the slot (24 B default, 48 B with `CONFIG_M17LINK_MSG_LONG`) |
| `M17L_QT_INVALID` | invalid UTF-8 or control characters (`m17l_quick_text_ok`) |

An empty slot is a slot with id 0; the list skips it and "+ Add a reply" uses it.

## The example set (HOST, measured in `test_examples_fit`)

| Hebrew | Bytes | Fits 24 B | English | Bytes | Fits 24 B |
|---|---|---|---|---|---|
| קיבלתי | 12 | yes | Received | 8 | yes |
| תודה | 8 | yes | Thank you | 9 | yes |
| אני בדרך | 15 | yes | On my way | 9 | yes |
| אגיע בעוד כמה דקות | 33 | **no** | Arriving in a few minutes | 25 | **no** |
| תתקשר אליי | 19 | yes | Please call me | 14 | yes |
| הכול בסדר | 17 | yes | All is well | 11 | yes |
| אני זמין | 15 | yes | I am available | 14 | yes |
| אני לא זמין | 20 | yes | I am not available | 18 | yes |
| אחזור אליך בהמשך | 30 | **no** | I will get back to you | 22 | yes |
| הודעה התקבלה | 23 | yes | Message received | 16 | yes |

With 24-byte slots, 8 of 10 Hebrew and 9 of 10 English examples fit; with 48-byte slots (the long store) all 20 fit.
A Hebrew letter takes 2 bytes. Shorter forms that fit: "אגיע בקרוב" (19 B), "אחזור אליך" (19 B), "Arriving soon"
(13 B). The radio refuses a text over the limit in the editor; nothing is cut.

## Screen fit (SIMULATION, 240x320)

Every quick-reply screen ran with `expect:m17a_layout=0` (nothing drawn outside the screen, no text over its row) in
English and Hebrew, with 24-byte replies and the longest examples (gallery 20–26). The list truncates a long reply
with an ellipsis; the preview shows it whole.

## Not done

- Reordering by drag is not possible on a keypad radio; Move up and Move down replace it.
- "Selected quick reply" is persisted by the storage adapter (QSEL, STORAGE_ADAPTER.md) but the radio keeps it in RAM.
