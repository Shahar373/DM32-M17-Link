<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Radio localization: optional Hebrew menus

Session 3, cycle 2 (overlay 0206, `CONFIG_LANG_HE`). English stays the default. Hebrew is an option in
**Settings > Display > Language** (listed as עברית), as RadioFoundry's Spanish, Italian, French and Chinese are.
It is on in m17link-experimental and off in m17link-daily. Message content in Hebrew does not depend on this
([HEBREW_SUPPORT.md](HEBREW_SUPPORT.md), overlay 0200): it works in an English UI.

## How it is built

| Part | Where | What |
|---|---|---|
| Switches | `config/features.mk`, `core/config.h`, `docs/build-config.md` | `CONFIG_LANG_HE`, `CONFIG_LANG_DEFAULT_HE`. Hebrew needs `CONFIG_M17LINK_HEBREW` (`#error` otherwise) |
| Catalog | `core/ui/lang/he.po` | RadioFoundry's format (`tools/i18n.py --new he`), header `X-Glyphs: hebrew`, `X-Language-Name: עברית`, `X-Language-Name-Latin: Hebrew` |
| Catalog tool | `tools/i18n.py` | A third glyph kind beside Latin-1 and CJK. A Hebrew catalog holds ASCII, font.h's glyphs, the Hebrew letters, geresh, gershayim and ₪, stored as UTF-8, which the Hebrew face draws. Anything else is an error at `--check` and `--gen` |
| Lists | `core/ui/ui_screens.c` | While Hebrew is the language in use, each list row is mirrored: the number and label on the right, the value on the left. Text keeps its logical order, and `gfx_text` reorders each piece. Body text already aligns each paragraph by its direction (overlay 0200) |
| Review table | `tools/radio_ui/he_translations.py` | The translations as one Python table (key → Hebrew). `--table he.po` prints English beside Hebrew for review. `he_translations.py he.po` fills the catalog's empty entries |

No string is compared after translation: every user-visible string goes through `TR()` and `TRN()`. The code
decides on ids and flags, never on shown text (the Home D codec chip uses a `vd1600` flag, not its label).

## Coverage

299 of 1,505 strings are translated (20 %). An untranslated string shows the English. The 299 cover the screens
used every day:

| Screen | Covered |
|---|---|
| Hub (main menu) | all rows and titles |
| M17 messages, inbox, sent (outbox), read, Write | all rows, states (waits for PTT, sending, sent, delivered, not sent), toasts, bodies |
| Quick replies | list, actions (edit, move, delete, copy, restore), toasts |
| Keypad editor | labels, counter, hints, toasts |
| Contacts, DMR messages | titles, "New contact", the DMR message rows |
| Radio (M17 apps & link, radio health titles) | rows and titles |
| Settings, Display, Sound | every Settings row; Display and Sound labels |
| Tools | title and the M17 rows |
| Notifications | all (list, live line, events) |
| Link quality | all |
| Home C and D | the labels |
| Hints | the common ones ("OK choose  Back", "1-8 open  Back" …) |

Not translated yet: Settings sub-screens other than Display and Sound (talk and listen, privacy, location,
connections, keys, advanced), the channel and zone editors, APRS, the satellite, hotspot and crash screens, and the
link-test detail lines. Each is a catalog edit with no code change.

**Kept in Latin on purpose:** M17, FM, DMR, RSSI, GPS, USB, PTT, TX, RX, APRS, CAN, SMS, OK, callsigns,
frequencies, numbers and units (MHz, dBm, %, B).

## Right to left: what was checked

| Case | Result (screenshots: RADIO_UI_REVIEW.html, group "תפריטים בעברית") |
|---|---|
| RTL alignment of lists | number and label on the right, value on the left |
| Cursor in the editor | moves the way the paragraph reads (Left = forward in Hebrew) |
| Mixed terms (הודעות M17, יישומי M17 וקישור) | correct order (UAX #9 subset, overlay 0200) |
| Numbers, frequencies, callsigns, battery % | left to right inside the Hebrew line |
| Wrap | at spaces, each paragraph right-aligned |
| Truncation | the end of a label is cut with an ellipsis, as in English |
| Buttons and hints | translated words. Key names (OK, #, *, 0-9) unchanged |
| Language picker | English stays the default; picking עברית switches at once; the choice is saved like the other languages |

Known rough edge: a Hebrew paragraph with several numbers and units on one line (link quality detail: "אות: -83
dBm, ממוצע אחרון -85 dBm") is correct per line but hard to read when it wraps. Putting each value on its own line
would fix it, and that is a string change.

## Cost

Measured on m17link-experimental (C-SKY GCC, `make stack-check`):

| | Flash | RAM |
|---|---|---|
| The Hebrew table itself (with another language already built) | +7,788 B | +8 B |
| The translation layer it switches on when no other language is built (the DM32 daily profile turns Spanish off: `CONFIG_LANG_ES=n`) | +23,524 B | 0 |
| Total in experimental | +31,312 B (75.6 % → 79.1 %) | +8 B |
| Daily image (Hebrew off) | +52 B: the language list names Hebrew | 0 |

The UI task stack is unchanged: 400 B free. Lists cost no time beyond one `strcmp` a draw.

## Adding or changing a translation

```bash
python3 tools/radio_ui/he_translations.py --table firmware/_work/pr/core/ui/lang/he.po
```

To change one, edit `HE` in `tools/radio_ui/he_translations.py`. Then refill a fresh catalog and remake overlay 0206
(the steps are in SESSION3_HANDOFF.md). RadioFoundry's rule holds: a string that is joined to other text keeps
the English's leading and trailing spaces (`tools/i18n.py --check` enforces it).
