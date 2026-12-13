<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Hebrew on the radio (Session 3, UI-4)

The DM32 shows Hebrew in M17 messages: the inbox, the Sent list, the read screen, quick replies and the write screen.
It is built with `CONFIG_M17LINK_HEBREW=y` (overlay 0200), which is on in `m17link-daily` and `m17link-experimental`.
The menus stay in English.

Session 1 wrote the reference: `host/sdk/python/m17link/bidi.py` and the 240x320 Pillow prototype
(`tools/ui_mock/hebrew_proto.py`, `docs/ui-ux/screens/hebrew/`). Session 3 ported it to C and fixed two bugs in it:
paired brackets (rule N0) were missing, and a long word after another word was not broken in `wrap()`.

## What is supported

| Item | Support |
|---|---|
| Letters | U+05D0–U+05EA (22 letters and 5 final forms) |
| Punctuation | maqaf U+05BE, geresh U+05F3, gershayim U+05F4, new sheqel sign U+20AA |
| Mixed text | Hebrew with Latin, digits, %, brackets, and Latin-1 (é, ü, °, ±, «») |
| Direction | Unicode Bidirectional Algorithm (UAX #9) subset: P2/P3 paragraph level, W1–W7, N0 brackets, N1/N2, I1/I2, L1, L2, L4 mirroring |
| Layout | RTL paragraphs are right-aligned and wrap at spaces. A word longer than a line is broken |
| Points (niqqud), cantillation | dropped when shown (the text keeps them) |
| Explicit embeddings and isolates (LRE, RLI, …) | not supported. The marks are dropped |
| Arabic shaping | not supported (Arabic letters show as '?') |
| Typing Hebrew on the radio | **not supported.** The keypad has no Hebrew layout. Opening the editor on a Hebrew text says "Hebrew text cannot be edited on the radio. Send it, or write a new one" |
| Hebrew menus | not done (optional in the brief). It needs a Hebrew catalog and a mirrored layout for every screen |

## How it works

1. **Display encoding.** The screen's text is single-byte (ASCII, RadioFoundry's glyph codes 0x80–0x88, Latin-1).
   Hebrew keeps its 2-byte UTF-8 form (D7 90–D7 AA, D6 BE, D7 B3/B4) and the sheqel its 3 bytes (E2 82 AA). Every
   character takes one cell. `GFX_MULTIBYTE` (`CONFIG_LANG_ZH || CONFIG_M17LINK_HEBREW`) turns on the multi-byte paths
   in `gfx.c`, `fmt.c` and `ui_screens.c`.
2. **Conversion** (`core/ui/m17h_text.c`). `m17h_utf8_to_display` checks UTF-8 strictly (overlong, surrogate, out
   of range or cut sequences become U+FFFD), turns controls into spaces, drops points and bidi marks, shows '?' for
   characters it cannot draw, never cuts a character, and ends a cut text with "…". `m17h_display_to_utf8` is the
   inverse, for sending.
3. **Reordering.** `gfx.c text()` reorders a line into visual order (`m17h_visual`) when it holds Hebrew. The work
   area is static (48 characters a line), so the UI task's stack is not touched. Only the UI task calls it.
4. **Glyphs** (`core/ui/m17h_font.c`, `m17h_font_data.inc`). There are 31 characters in each of the five cell sizes
   the DM32 uses (6x12, 8x16, 9x18, 12x24, 16x32), anti-aliased at 2 bits a pixel, in RadioFoundry's glyph format.
   `tools/radio_ui/hebfont.py` rasterizes them from Liberation Mono Bold 2.1 (OFL-1.1), scaled to the Latin
   font's capital height and centered in the cell.

## Font format and cost (answers Q-5)

| Item | Bytes |
|---|---|
| Glyph data and index, 31 characters × 5 sizes | 6,542 |
| Bidi, conversion and drawing code | about 4,500 |
| Total flash, `m17link-daily` (measured: 659,616 → 670,664 B) | +11,048 (1.2 % of 880 KB) |
| RAM: line work area, visual buffer (160 B), font face table | +592 |
| UI task stack, static worst case | 416 B free with Hebrew (428 without). Every task fits (`make stack-check`) |

Format: each size is a table of `{code point, glyph offset}` sorted by code point, searched by binary search, then
RadioFoundry's 2 bpp glyph rows (top offset, rows, width). A 1 bpp variant would halve the data (about 3.3 KB) at
the cost of smooth edges. It is not needed while flash is at 74 %.

License: the bitmaps are a derivative of Liberation Mono Bold and stay under OFL-1.1. The license text is in the
generated file, the font is credited in `THIRD_PARTY_NOTICES.md`, and the bitmap face is not called "Liberation" (a
Reserved Font Name).

## Tests

| Test | What it checks | Result |
|---|---|---|
| `tests/unit/test_m17h_text.c` (ctest `m17h_text_unit`) | 23 required sentences, malformed and cut UTF-8, display conversion and the ellipsis, cut, 70-letter line, empty input, round trip | pass at -O0/-O2/-Os/-O3, ASan and UBSan clean, no warnings (-Wall -Wextra -Wshadow) |
| `tests/sdk/test_m17h_diff.py` | the C port against `bidi.py`: required sentences, 5,000 random lines, and 5,000 against python-bidi ≥ 0.5 (a Rust UAX #9) | pass |
| `tests/sdk/test_bidi.py` | `bidi.py` itself, with the N0 and `wrap()` fixes | pass (16 tests in both files) |
| uiSim screenshots | inbox, read, quick replies, write | [gallery](../development/ui-previews/session3/index.html) |

Example vectors (logical → visual, left to right):

| Logical | Visual |
|---|---|
| `בדיקה (ABC) 123` | `123 (ABC) הקידב` |
| `סוללה 85%` | `85% הללוס` |
| `התקבל, תודה!` | `!הדות ,לבקתה` |
| `א (b) c` | `c (b) א` |

## Known limits

| Limit | Effect | Who |
|---|---|---|
| A message holds 80 bytes (`M17L_MSGR_TEXT`) | about 40 Hebrew letters. A longer text is cut on a character boundary when it is received | Session 2: raise to 160 bytes or more |
| A stored quick message holds 24 bytes (`M17L_MSGR_QUICK_LEN`) | 11–12 Hebrew letters. "אצור קשר בהמשך" (28 B) does not fit, so the ten Hebrew replies are in flash, not in the stored list | Session 2: raise to 48 bytes |
| No isolates | in a row that starts with a Latin callsign ("4X1ABC: …"), the trailing punctuation and "…" of a Hebrew text show on the right, as UAX #9 requires for an LTR line | accepted |
| No typing | Hebrew is read, replied to with quick replies, or written in Studio | — |
| Contact names | the codeplug's names are single-byte. Hebrew contact names need a codeplug format change | RadioFoundry / Session 1 |

## Quick reply sync format (answers Q-3)

A versioned UTF-8 JSON document. Studio writes it, and the radio reads it over the host link (Session 2 owns the
transport, so this is a request).

```json
{
  "format": "m17link.quick_replies",
  "version": 1,
  "max_bytes": 48,
  "replies": [
    { "id": 1, "text": "התקבל" },
    { "id": 2, "text": "בדרך" }
  ]
}
```

Rules:

- Text is UTF-8, NFC, without control characters or bidi marks. `max_bytes` counts UTF-8 bytes, not characters.
- `id` is 1–99 and keeps a reply's place when Studio reorders the list. The radio shows the replies in list order.
- A reader takes any `version` ≤ the one it knows and ignores unknown keys. A higher major version is refused with a
  message, not guessed at.
- The radio checks every text with `m17h_utf8_to_display` rules. A text that does not fit is refused whole, never
  cut.
- On the radio, the record is the messenger's existing quick list (`m17l_msgr_t.quick`), with its existing
  versioned save image. No second store.
