# Phase 19A: quick replies (19A.5)

## What exists, and what is new

- **Kept from Phase 11.** These stay unchanged:
  - The radio's own 8 slots (`m17l_msgr_t.quick`, 24 bytes each, stable ids 1..99, synced to the host with `m17l_qsync`).
  - The 10 Hebrew built-ins (`qk_he`, compiled in, read only).
  - The Phase 11 quick list in Write (`*` in the editor).
  - The Phase 11 change actions (QK_ACT): edit, move up, to the top, delete, restore.
- **New: the quick reply manager.** It opens from the Chats menu → Quick replies, or from the message actions and the
  chat menu → Quick reply (addressed to that chat).
  - **Rows.** The radio's own replies come first, favorites first and marked `*`. Then the built-ins ("built in"),
    then "+ Add a reply" with the used count (n/8).
  - **Header.** "For:" names who a reply would be for. When all 8 slots hold a reply, the header also says "Storage
    full: delete a reply to add another." and the Add row is dim. Selecting it gives the toast "Quick replies are
    full: delete one first" and nothing else happens.
  - **OK → preview** (`m17a-qprev`). It shows the full text and its size against the limit, for example "11/24
    bytes, my reply". Its rows:
    - Use in a message;
    - Edit it, then send;
    - Add to / Remove from favorites (own replies);
    - Delete (own replies), which goes to the confirmation.
  - **`#` → the Phase 11 change actions**, which keeps reordering: move up and to the top.
- **"Save as a quick reply"** in the message actions copies a message's text into the first free slot. It is refused
  with a message if the text is over 24 bytes or the store is full.

## No unattended send

- **"Use in a message" opens Write** with the text and the destination filled in. The message goes out only when the
  operator selects **Send** there, which is the Phase 11 user-confirmed send.
- **"Edit it, then send"** opens the keypad editor on that text first.
- **Neither sends.** Flows `quick-use-needs-send` and `quick-edit` end on Write or the editor with
  `expect:m17a_sends=0`.

## Defaults (synthetic)

- **The firmware's default slots were not changed.** They are part of the quick-sync contract the host SDK reads, so
  "On my way", "QSL" and the rest stay.
- **The Phase 19A demo set** is the one the brief asked for, loaded by the simulator only:
  `messenger_sim.py demo quick-replies`. Slot by slot: Received, Thank you, Please call me, I will arrive later,
  Everything is fine, I am available, I am unavailable, תודה, קיבלתי. It fills all 8 slots, so it also shows the
  full state.
- **The Hebrew equivalents** are the built-ins, which are always present below the own slots: התקבל, בדרך, הגעתי,
  הכול תקין, ממתין, חזור שנית, צור קשר, שלח מיקום, לא זמין, אצור קשר בהמשך.

## Model and persistence

- **Favorites are kept by stable id**, not by slot. A reorder keeps them (`m17l_conv_state_t.qfav`).
- **Deleting a reply clears its favorite mark** (`m17l_conv_quick_delete`).
- **The texts persist where Phase 11 persists them** (the messenger image). The favorite marks are in the Phase 19A
  local-state image (`m17l_conv_state_save`, STORAGE_INTERFACE.md), which nothing stores yet: **volatile**.

## Tests

- **HOST.** `test_m17l_conv.c` checks the order with favorites, the add refused when full, delete-and-favorite, and a
  long build with 12 slots of 48 bytes.
- **SIMULATION flows.**
  - `quick-full`: the toast shows and nothing is added.
  - `quick-delete-cancel`: Cancel removes nothing.
  - `quick-delete`: 8 slots become 7.
  - `quick-add`: through the editor, back to the manager.
  - `quick-favorite`
  - `quick-use-needs-send`
  - `quick-edit`
