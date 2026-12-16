<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.2: Hebrew keypad reference

Source: `m17h_input.c` (the key maps) and `in_key()` in `m17link_ui.c` (the editor). Reviewed in the simulator
(SIMULATION). **No key assignment was changed in Phase 19B**: the review found no defect that a key change would fix.
The final-letter problem in search is solved by folding (HEBREW_SEARCH.md), not by the keypad.

## Letter keys

Press a key repeatedly to step through its letters (multi-tap). The next key, or a pause of 1 second, accepts the
letter. Hold a key to enter its digit directly.

| Key | Hebrew, layout A (default) | Hebrew, layout B (phone order) | English (ABC / abc) |
|---|---|---|---|
| 1 | . , ? ! - : ( ) / % ₪ ׳ ״ 1 | the same | . , ? ! - : ' " ( ) / @ % & 1 |
| 2 | א ב ג 2 | ד ה ו 2 | A B C 2 |
| 3 | ד ה ו 3 | א ב ג 3 | D E F 3 |
| 4 | ז ח ט 4 | מ ם נ ן 4 | G H I 4 |
| 5 | י כ ך ל 5 | י כ ך ל 5 | J K L 5 |
| 6 | מ ם נ ן ס 6 | ז ח ט 6 | M N O 6 |
| 7 | ע פ ף צ ץ 7 | ר ש ת 7 | P Q R S 7 |
| 8 | ק ר ש 8 | צ ץ ק 8 | T U V 8 |
| 9 | ת 9 | ס ע פ ף 9 | W X Y Z 9 |
| 0 | space, 0 | space, 0 | space, 0 |

Layout A is the start-up layout in every profile that has the editor (`CONFIG_M17LINK_INPUT_LAYOUT=0`); layout B is
selectable on the radio: Messages, settings, **Hebrew keypad** (A, alphabet / B, phone). The editor shows the layout
in use under the text ("Keypad A (alphabet)").

## Final letters

The setting Messages, settings, **Final letters by themselves** is on by default. While it is on:

- the multi-tap cycle skips the final forms (key 6 on layout A gives מ נ ס 6, not מ ם נ ן ס 6);
- the editor writes the final form at the end of a word (כ→ך, מ→ם, נ→ן, פ→ף, צ→ץ) and the regular form inside a
  word, as soon as the word ends (space, punctuation, the end of the text when finishing);
- a one-letter word keeps the regular form (the prefixes מ-, כ-, ב-: "התקבל מ-RADIO");
- the letter being typed at the cursor stays open until the word ends.

With the setting off, the final forms are in the cycle (the table above) and nothing is changed automatically. In
search the automatic finals are always off, and folding makes both forms equal.

## Editor keys

| Key | Action |
|---|---|
| 0–9 | multi-tap letters; hold: the digit |
| # | next input mode: Hebrew → ABC → abc → 123 → Hebrew |
| * | open the quick replies (when writing a message; not in search or quick-reply editing) |
| hold * | delete the previous word |
| Back | delete the character before the cursor; on an empty text: leave |
| hold Back | leave without keeping the text ("Changes not kept") |
| Left / Right | move the cursor (reversed in Hebrew, so the arrow points the way the cursor moves) |
| Up / Down | cursor to the start / the end |
| OK | accept the open letter; if none is open, finish (send preview, save, or search) |

The DM-32 has no Left/Right keys; there the cursor moves with Up and Down only inside a line.

## Review findings

| Checked | Finding |
|---|---|
| Letter grouping | every Hebrew letter reachable on both layouts; finals next to their regular forms |
| Multi-tap, time-out | 1 s, as in Phase 16.2 |
| Numeric mode | `#` reaches 123; a long press gives a digit in any mode |
| Language switch | `#` cycles; the mode is shown in the editor's title bar |
| Deletion | Back deletes one character (a whole Hebrew letter, never half of it), hold * one word |
| Cursor | moves by character, mirrored in Hebrew |
| Space, punctuation | 0 and 1; ₪ ׳ ״ on 1 in Hebrew mode |
| Final letters in search | **fixed by folding** (Phase 19A K-19A-2) |
| Callsigns in search | slow in Hebrew mode (each digit is a long press); `#` to 123 is faster. Not changed (K-19A-8) |
