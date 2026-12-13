<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Hebrew and English keypad input on the radio

Session 3, cycle 2 (overlay 0204, `CONFIG_M17LINK_INPUT`). It is in the m17link-experimental image and off in
the daily one. Tests are in [KEYPAD_INPUT_TESTS.md](../development/KEYPAD_INPUT_TESTS.md). Screenshots are in
[RADIO_UI_REVIEW.html](../development/ui-previews/session3/RADIO_UI_REVIEW.html), group "כתיבה במקלדת".

## Parts

| Part | File | What it does |
|---|---|---|
| Engine | `firmware/rf_tree/core/ui/m17h_input.[ch]` | Multi-tap, cursor, finals, languages and the byte budget. Pure logic: no drawing, no clock of its own (the caller passes `now`), no allocation |
| Editor screen | `firmware/rf_tree/core/m17link/m17link_ui.c`, screen `m17a-input` | Draws the text in visual order and maps the DM32 keys to engine calls |
| Wiring | overlay 0204 | `SCR_M17A_INPUT`, the screen table, `*` counted as typing (so it does not open Quick settings), the switches, `--map D` in the simulator |

## The DM32's keys

From `boards/dm32/board.c` (the simulator's `SIM_MAP_D` copies it):

| Key | Action in RadioFoundry | In the editor |
|---|---|---|
| 0-9 | digits | tap: cycle the key's letters; hold: type the digit |
| `*` | QUICK (Quick settings) | tap: insert a quick reply at the cursor; hold: clear the text |
| `#` | CONTEXT (hold: talk-target picker, global) | tap: next language (עב → ABC → abc → 123) |
| Green | SELECT (OK) | close the open letter; with none open: done, back to Write |
| Red | BACK (hold: Home, global) | delete before the cursor; on an empty text: leave. Hold: cancel (Home, the text is not kept) |
| Up / Down | NAV_UP / NAV_DOWN | cursor to the start / end |
| Left / Right | NAV_LEFT / NAV_RIGHT (hold: USER_1 / USER_4) | cursor, the way the paragraph reads: in Hebrew, Left moves forward |
| SK1, SK2, PTT | MONITOR, AB, PTT | unchanged. PTT never sends from the editor |

A held `#` and a held Back keep their global meaning on every screen, so the editor does not use them.

## Two Hebrew key maps

The operator picks one in Messages > Sharing and receipts > Hebrew keypad. `CONFIG_M17LINK_INPUT_LAYOUT` sets the
default.

| Key | A, alphabet (default) | B, phone |
|---|---|---|
| 1 | `. , ? ! - : ( ) / % ₪ ׳ ״ 1` | same |
| 2 | א ב ג 2 | ד ה ו 2 |
| 3 | ד ה ו 3 | א ב ג 3 |
| 4 | ז ח ט 4 | מ ם נ ן 4 |
| 5 | י כ ך ל 5 | י כ ך ל 5 |
| 6 | מ ם נ ן ס 6 | ז ח ט 6 |
| 7 | ע פ ף צ ץ 7 | ר ש ת 7 |
| 8 | ק ר ש 8 | צ ץ ק 8 |
| 9 | ת 9 | ס ע פ ף 9 |
| 0 | space 0 | space 0 |

English uses the usual phone map (2 ABC … 9 WXYZ). Its key 1 adds `' " @ &`. "123" types digits with one tap.

With automatic finals on (the default), the cycle skips ך ם ן ף ץ. The engine writes them at the end of a word.
With it off, the finals stay in the cycle and nothing is changed for the operator.

Press counts for the test sentences, typed fast (A / B): שלום עולם 19 / 19, התקבל 9 / 12, בדרך 7 / 6,
אני מגיע בעוד 10 דקות 30 / 35, נפגש בשעה 18:30 30 / 30. Over all 14 sentences: A 225, B 228. They are about equal.
A is easier to learn, since nothing on the DM32's keys shows Hebrew. B is the layout people who typed Hebrew on a
feature phone already know.

## Behaviour

- **Cycling:** each tap of the same key within 1 s (`M17H_IN_TAP_MS`) replaces the open letter with the next one.
  Another key, a pause of 1 s, or OK closes it.
- **Timeout and manual confirm:** a pause closes the letter (`m17h_in_tick` from the UI tick). OK closes it at once,
  so two letters on the same key can follow without waiting.
- **Long press:** a held digit key types its digit as a new character. The letter before it stays.
- **Backspace, clear, cursor:** Back deletes the whole character before the cursor (never part of a UTF-8 sequence).
  Hold `*` clears. The cursor moves by characters.
- **Language:** `#` cycles עב, ABC, abc, 123. The editor opens in the language used last.
- **Punctuation:** key 1, in every language. Repeated punctuation ("?!", "...") works like letters.
- **Quick replies:** `*` inserts one at the cursor, whole or not at all ("This reply does not fit in the message").

## Final letters

`norm_finals` runs after every change:

1. A letter followed by a Hebrew letter, geresh or gershayim gets its base form. "מלך" + "ה" becomes "מלכה".
2. A one-letter word keeps the base form, so "מ-RADIO" stays "מ-".
3. The open word stays as typed: the letter at the cursor is still being written.
4. Otherwise a letter at the end of a word takes its final form (final = base − 1 in Unicode for כמנפצ).

OK (done) closes every word, including the last. A letter typed after a final turns it back. Tests cover
מלך, שלום, זמן, סוף and עץ, and a letter typed after a final.

## Storage: logical UTF-8

The buffer holds logical UTF-8 from the first key to the messenger (`m17l_msgr`). Only the editor's drawing
reorders a copy of each line (`m17h_levels`, `m17h_order`), the same as every other Hebrew text on the radio. The
stored payload is never reversed. The engine refuses:

- a starting text longer than the capacity, or one that is not valid UTF-8 (`m17h_in_init` returns false, and the
  editor starts empty);
- a character that does not fit. The key does nothing and the toast "The message is full" shows. The cycle skips
  letters that would not fit, so a key never cuts a character in half;
- an insert that does not fit. It is refused whole, never cut.

The capacity is `min(M17L_MSGR_TEXT, 160)`: 80 bytes today, about 40 Hebrew letters. The engine and screen already
work with 160 (unit tests at both) for when Session 2 raises the message size (S2-1). A quick reply is edited with
its own limit, `M17L_MSGR_QUICK_LEN` (24 bytes today, 48 after S2-2). Nothing assumes 48.

## The editor screen

Top to bottom:

1. The title "Write" and the language.
2. The destination: "To: 4X1ABC" or "Everyone" ("My quick reply" when editing a reply).
3. The text box, wrapped and drawn in visual order. The open character is on the focus color, and a caret marks the
   cursor.
4. A key-help line: the open key's characters with the current one marked, or the keypad name.
5. The count: "17/80 B  63 left  1 line".
6. The hint: "OK done  Back del  # lang  * quick".

Cancel is a held Back. Confirm is OK, which returns to Write, where Send sends. Nothing is sent from the editor, so a
preview never transmits.

## Memory, stack, reentrancy

| | Cost |
|---|---|
| Flash | +4,576 B in experimental (engine about 2.3 KB, the screen the rest) |
| RAM | +312 B static: the editor state (`m17h_in_t`, 161 B buffer) and the drawing work arrays. Nothing on the stack beyond the frames below |
| Stack | `m17h_in_*` frames 0–56 B. The UI task's deepest path is unchanged: 1,468 of 2,064 B, 400 B free (`make stack-check`) |
| Rendering | a redraw on each key, and on the tick only while a letter is open. Work is linear in the text (at most 160 B). Not timed on hardware (none was used) |

The editor state and work arrays are static. Only the UI task touches them: the key handler, the screen's draw and
`ui_m17a_tick` all run in `ui_task`, and none is called from an interrupt or another task. One editor exists at a
time (the screen is not reentrant: the quick-reply picker that `*` opens inserts into the same editor after it
returns). The same holds for `m17h_visual`'s work area and for `ui_message_scratch` in the All messages list.

## Settings and persistence

The Hebrew keypad (A/B) and automatic finals settings live in RAM and reset at power-off. `M17L_APPS_NO_PERSIST`
is 1 on the DM32. Keeping them needs the messenger's persistence or a settings slot (S2-9).
