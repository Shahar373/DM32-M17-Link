# Phase 19A: Hebrew keypad input review (19A.7)

Phase 19A did not change the keypad editor's character sets or its behavior (`core/ui/m17h_input.h`, Phase 11). This
is a review of the editor as the new screens use it. It adds one mode.

## The editor as used

| Use | Opens from | Limit | Draft | Notes |
|---|---|---|---|---|
| Write a message | Write, Reply, Chat menu → Write, quick reply → Edit | 80 B (160 with MSG_LONG) | yes: follows the typing (Phase 11) | `*` opens the quick list |
| Edit a quick reply | Quick replies → `#` → Edit, or + Add a reply | 24 B | no | Phase 11 |
| **Search** (new) | Chats menu → Search messages | 24 B | **no** (excluded from draft tracking) | Label "Search the messages for"; OK runs the search; final letters are **not** written automatically, so the search matches what was typed |

- **The two keypad layouts are unchanged.** A (alphabet) and B (phone) are chosen in Messages → Settings. `#` switches
  between Hebrew and English. A held `*` deletes a word. Back deletes; a held Back cancels.
- **Bytes.** A Hebrew letter takes 2 bytes, and the editor shows bytes used, bytes left and lines. 80 bytes are 40
  Hebrew letters, so mixed messages near the limit are common. The simulator scenarios use 63-78 byte texts.

## Findings

1. **Digits are a long press in both layouts.** The simulator flows type "08" for the search as `long:0 long:8`.
   Searching for a callsign therefore needs English mode and multi-tap. This works, but it is slow (8+ presses for
   "4X1").
2. **The search matches bytes** (`m17l_conv_match`: ASCII case folding only).
   - A Hebrew word written with a final letter (ם) does not match the same word typed with the regular form (מ).
   - Niqqud is not folded.
   - The editor writes final letters only at word ends when auto-final is on, and search turns auto-final off. A
     search for "שלום" typed without auto-final ends in "מ" and misses "שלום" in a message.
   - Follow-up recorded: K-19A-2 and IR-19A-3, fold final letters in `m17l_conv_match`, about 40 B of code.
3. **Characters the font does not have draw as `?`** (for example 👍 and ✓). The layout stays correct (flow
   `rtl-unsupported`). The stored text is unchanged.

## Memory cost of Hebrew in Phase 19A (lean, measured from the linked image)

| Item | Bytes |
|---|---|
| `lang_he_text` growth (118 strings) | 3,125 flash |
| `lang_en_text` growth (the same keys in English) | 2,138 flash |
| Editor search mode | under 100 flash, 1 B RAM (`in_search`) |
