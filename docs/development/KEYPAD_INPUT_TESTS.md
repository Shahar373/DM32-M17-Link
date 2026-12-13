<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Keypad input tests

Two levels test the Hebrew and English keypad input ([HEBREW_INPUT.md](../architecture/HEBREW_INPUT.md)). Both
are deterministic: time is a parameter (unit) or the simulator's clock (end to end), never the wall clock.

| Level | File | Checks | Runs |
|---|---|---|---|
| Engine unit tests | `tests/unit/test_m17h_input.c` (ctest `m17h_input_unit`) | 512 | `cmake --build build && ctest --test-dir build`; also at -O0, -O2, -Os with ASan and UBSan |
| End to end in uiSim | `firmware/rf_tree/tests/host/m17lInputTest.c` | 129 per layout | `make -C firmware/_work/pr/tests/host m17lInputTest && …/m17lInputTest`; layout B: build with `M17L_LAYOUT=1`, run with `--layout 1` |

Results of the last run (2026-12-13): 512 of 512 unit checks, 129 of 129 on layout A, 129 of 129 on layout B, ctest
9/9. The simulator output is in `docs/development/ui-previews/session3/review/keypad_a_results.txt` and
`keypad_b_results.txt`.

## End to end: what one sentence does

For each sentence, `m17lInputTest`:

1. builds a key script from the engine's own key sets (`m17h_in_keyset`, the same tables the radio uses). It needs
   no hand-written key list, so layout B is tested with the same code;
2. resets the simulator and opens Hub, 8 (M17 messages), Write. With empty text that opens the editor;
3. presses the keys: **fast** (150 ms a press, OK between two letters on the same key) and **slow** (a 1.1 s pause
   after each character, so the time-out closes it);
4. checks that the editor is still open and that **nothing was sent** while typing;
5. presses OK (done) and then Send on Write;
6. reads the newest message from the messenger's Sent list and compares its UTF-8 **byte for byte** with the
   intended text.

The simulator has no radio. "Sent" goes through the messenger's real code to the simulated packet path
(`sim/m17l_apps_sim.c`). Nothing is transmitted.

## Sentences (layout A / B: presses when typed fast)

| Text | Bytes | A | B | Result |
|---|---|---|---|---|
| שלום עולם | 17 | 19 | 19 | same bytes, fast and slow, A and B |
| התקבל | 10 | 9 | 12 | same |
| בדרך | 8 | 7 | 6 | same (ך written at the end) |
| מה המצב? | 14 | 15 | 13 | same |
| אני מגיע בעוד 10 דקות | 36 | 30 | 35 | same (digits by a held key) |
| בדיקת קשר 123 | 21 | 19 | 20 | same |
| התקבל מ-RADIO A | 21 | 30 | 33 | same (one-letter word "מ" keeps its base form; English upper case) |
| סוללה 85% | 14 | 31 | 29 | same |
| נפגש בשעה 18:30 | 23 | 30 | 30 | same |
| מלך | 6 | 7 | 7 | same (final) |
| שלום | 8 | 10 | 9 | same (final) |
| זמן | 6 | 5 | 5 | same (final) |
| סוף | 6 | 8 | 7 | same (final) |
| עץ | 4 | 5 | 3 | same (final) |

## Behaviours

| Behaviour | Where tested | Check |
|---|---|---|
| Same key twice (time-out, and OK between) | unit `test_by_hand`; e2e slow and fast runs | two letters, not a cycle |
| Rapid typing | e2e fast (150 ms a press) | intended bytes |
| Slow typing | e2e slow (1.1 s after each character) | intended bytes |
| Time-out | unit (1 s); e2e slow | letter closed by the clock |
| Cycle wraps (ב ג 2 א ב) | unit | wraps to the first letter |
| Backspace | unit `test_cursor_and_back`; e2e "cursor" | deletes a whole character |
| Cursor | unit; e2e "cursor": type שלום, Right Right, Back, type ל | the stored text is שלום |
| Language switch | unit `test_lang_and_punct` | עב → ABC → abc → 123 |
| Repeated punctuation | unit ("..." and "!") | |
| Held key types the digit | unit; e2e sentences with digits | |
| Invalid UTF-8 | unit `test_malformed`: a stray continuation byte, a cut letter | `init` refuses it; Back removes one byte at a time, never more |
| Full buffer | unit `test_budget`; e2e "full": 41 × א | 40 letters (80 B) kept, the 41st refused with a toast, 80 B sent |
| Maximum length 160 | unit `test_budget` (80 letters) | |
| Cycle skips what does not fit | unit (79 B used: Hebrew skipped, ASCII fits) | no split character |
| Quick reply insert | unit (whole or refused); e2e "clear and quick": hold `*`, then `*` 1 | התקבל sent |
| Cancel | e2e "cancel": hold Back | Home, nothing sent |
| Back on an empty editor | e2e | returns to Write |
| Preview without TX | e2e "preview": type, OK, Back | Messages, the Sent list unchanged |
| Finals and correction | unit (מלך + ה, ם then ת); e2e finals | final at word end, base form when the word goes on |
| Quick reply edit (24 B limit) | e2e "quick edit", "quick full" | the messenger's list holds the edit; 12 letters (24 B), the 13th refused |
| Quick reply move, restore, copy | e2e | order changed, defaults restored, a built-in copied into a freed place |
| All messages filter | e2e "all" | All = M17 + DMR; OK on a DMR row opens RadioFoundry's `message` screen |
| Notifications, link quality | e2e | the screens open (link quality with nothing reported says so) |

## Screenshots

`m17lInputTest --shots DIR` saves the editor before OK for each sentence. `tools/radio_ui/session3_review.py`
collects five of them for layout A and two for layout B into the review package (`editor_*.png`).
