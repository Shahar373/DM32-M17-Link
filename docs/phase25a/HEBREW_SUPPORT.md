<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: Hebrew and English in E.3

E.3 uses the project's existing Hebrew infrastructure only: the Hebrew UI catalog (`core/ui/lang/he.po`), the
Hebrew bitmap font and visual-order conversion `m17h_utf8_to_display()` (`core/ui/m17h_text.c`), and the level
check `m17h_disp_level()`. It adds no font, no glyph and no translation key.

## Direction rules

| Text | Direction | How |
|---|---|---|
| Labels ("Last heard", "Messages", "RSSI", "From", "To") | the UI language's: right-aligned in Hebrew | `at_start()`; the UI is RTL when `TR(M17H_HOME_LAST)` contains Hebrew |
| Values (frequency, dBm, counts, ages, callsigns, "3/16") | always left to right, at the end side (left in Hebrew) | `at_end()`; never converted, so digits and callsigns are never reversed |
| Channel name | its own: a name with Hebrew letters is right-aligned | `is_rtl()` on the name |
| Message text | its own, through the messenger's converter | `text_line()`; the same function the messenger uses, so a message looks the same on the home and in the conversation |
| Mode row | left to right (technical items) | `item()` |
| Negative dBm | "-101 dBm" in both languages | the minus sign stays before the digits |
| Time | "12:35 UTC", "5s", "5s ago" / "קודם 5s" | the age word from the catalog, the number left to right |

## Cases checked (SIMULATION, pictures in the gallery)

| Case | Picture | Result |
|---|---|---|
| Hebrew UI, every state | `e3_he_dark_01..25` | Labels right, values left, no reversed number |
| Hebrew message in an English UI | `e3_en_dark_06_msg_he` | Right to left, comma kept in place |
| English message in a Hebrew UI | `e3_he_dark_07_msg_en` | Left to right, ellipsis in the middle |
| Mixed message "QSL תודה על ה-QSO ב-438.725" | `e3_he_dark_25_mixed` | Laid out by the Unicode bidi rules for a paragraph that starts in Latin; "438.725" intact |
| Mixed channel name "ממסר Carmel ..." | `e3_he_dark_25_mixed` | Right-aligned, word order correct |
| Long text | `07_msg_en`, `21_long_name` | Truncated with an ellipsis, never wraps into the next row |
| Hebrew translations of codec words | `V 3200` → "ק 3200", `V+D 1600` → "ק+נ 1600" (existing keys) | |
| Missing glyphs | none seen: every Hebrew letter used is in the existing font | the converter maps final forms and punctuation |

## Known limits

- "(status)" (a status report with no text) is English in both languages. The messenger shows the same string; it
  has no translation key. See [KNOWN_ISSUES.md](KNOWN_ISSUES.md) K-05.
- Zone names, channel names and the hint bar come from the channel data and RadioFoundry, unchanged.
- Translations were not reviewed by a native speaker in this phase.
