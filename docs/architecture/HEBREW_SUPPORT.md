# Hebrew on the DM32 display (Phase 9.3)

Status: **host reference implementation HOST_VERIFIED; radio rendering NOT_IMPLEMENTED.** Screens below come from
the repository's Pillow design simulator, not from RadioFoundry uiSim and not from a radio.

## 1. What already works

- UTF-8 end to end: VD text, SMS packets and DATA ONLY carry bytes; Studio shows and edits Hebrew (Qt does bidi) and
  the new DATA ONLY tab right-aligns RTL paragraphs. Tested with the five required sentences
  (`tests/sdk/test_payloads.py`, `tests/integration/test_data_only_studio.py`).
- Byte cost: a Hebrew letter is 2 bytes in UTF-8. VD's `TEXT_MAX` counts bytes, so a Hebrew message holds about half
  as many letters as an English one; Studio's counters show bytes.

## 2. Why reversing the string is wrong

Text must stay in **logical order** in storage, on air and over KISS. Only the display line is reordered, after line
breaking. Reversing breaks numbers ("12" → "21"), Latin words, punctuation and brackets, and makes line wrapping
start from the wrong end. Example: `אני בדרך לנקודה 12` must show as `12 הדוקנל ךרדב ינא` (left to right), not
`21 הדוקנל ךרדב ינא`.

## 3. Algorithm: a UAX #9 subset — `host/sdk/python/m17link/bidi.py`

Paragraph direction from the first strong character (P2/P3); weak types W1–W7 (numbers with `.`, `,`, `:`, `-`, `%`
behave correctly next to Hebrew); neutrals N1/N2; levels I1/I2; trailing whitespace L1; reordering L2; bracket
mirroring L4. Explicit embeddings/isolates and Arabic shaping are deliberately left out. The code is written for a
line-by-line C port: fixed tables, no recursion, two byte arrays of the line length.

Verification: hand-derived expectations for the required sentences, and a 3000-case differential fuzz against the
independent `python-bidi` implementation (`tests/sdk/test_bidi.py`): all agree.

| Logical (stored, sent) | Display, left to right | Alignment |
|---|---|---|
| שלום עולם | םלוע םולש | right |
| אני בדרך לנקודה 12 | 12 הדוקנל ךרדב ינא | right |
| Radio A התקבל בשעה 18:30 | Radio A 18:30 העשב לבקתה | left (first strong letter is Latin) |
| המרחק הוא 1500 מטר | רטמ 1500 אוה קחרמה | right |
| בדיקה ABC 123 שלום | םולש ABC 123 הקידב | right |

## 4. Rendering pipeline for the firmware

1. UTF-8 decode to code points (Hebrew U+05D0–U+05EA, points U+05B0–U+05C7 optional).
2. Word wrap on the **logical** text using glyph advance widths (`bidi.wrap`).
3. For each line: levels (`bidi.levels`) with the **paragraph's** direction, then reorder (`bidi.visual`).
4. RTL paragraph → right-align; draw glyphs left to right.
5. Scrolling: by logical line; message previews = first wrapped line.

Prototype screens (240×320, `tools/ui_mock/hebrew_proto.py`): `docs/ui-ux/screens/hebrew/hebrew_inbox.png`,
`hebrew_read_wrap.png` (wrap of a mixed paragraph with numbers, brackets and Latin), `hebrew_read_mixed.png`.

## 5. Resource estimate

Measured with the prototype (`glyph_cost.json`): the 27 Hebrew letters (22 + 5 final forms) as 1-bpp bitmaps with a
4-byte header each: **332 B at 12 px, 566 B at 16 px, 684 B at 20 px.** Two sizes ≈ 0.9–1.3 KB of flash. The bidi
code is estimated at 1–2 KB of flash (to be measured after the C port). RAM: two arrays of the line length (≤ 64 B
each) on the caller's stack, plus the line buffer; no heap. Speed: O(n) per line, a 40-character line is a few
thousand instructions — negligible next to drawing.

Flash headroom must be checked on the target profile: the `m17link-c1a` diagnostic image is at 73.42 % flash and
85.98 % RAM; `daily` had 306,916 B flash free (firmware/RESOURCE_REPORT.md). Q-5 asks ChatGPT for RadioFoundry's font
format, which decides the real cost.

## 6. Plan

1. C port of `bidi.py` with the Python tests' vectors as unit tests (`tests/unit`), joint review.
2. Hebrew glyphs in RadioFoundry's font format at one size; measure flash/RAM.
3. uiSim screens: inbox, read, compose preview, contact names; screenshots from uiSim.
4. Input on the radio: Hebrew text entry with a keypad is a separate UX problem; until then compose in Studio or
   pick quick replies (Phase 9.2).
