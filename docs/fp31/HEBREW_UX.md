<!-- SPDX-License-Identifier: MIT -->
# Hebrew-only user experience

2026-12-24. Requirements PD-80 to PD-82. Each component's owner implements its own screens.

## Where we are

| Surface | Today | Gap | Owner |
|---|---|---|---|
| Radio | Hebrew catalog, Hebrew default in `m17link-fp3-full`; compact Hebrew encoding (`HE_COMPACT`); English catalog also built | audit English leftovers; decide on removing English | S3 |
| Web (vgw) | `he` and `en`, same 762 keys; **defaults to English** unless the page sets `defaultLang=he` | default Hebrew, remove the switch from the normal level | S4 (shell), each session for its feature |
| Studio | mostly English; Hebrew in three views | largest gap | S2 |
| Telegram | Hebrew chosen by the sender's `language_code` | Hebrew always | S4 |
| Updater, setup, recovery texts | new (updater) / Hebrew install guides exist | Hebrew from the first screen | S1 |
| Windows batch files | English console output | Windows console renders RTL badly: user flows move into the GUI; batch files stay engineering tools | S1, S2 |
| Phase 10 and Home Station UIs, SDR tools | English or mixed | **out of FP3.1 scope** unless the owner says otherwise | — |

## Rules

1. Text comes from a catalog keyed by stable codes. Engineering logs, API codes, identifiers and file names stay English.
2. An unknown code shows a generic Hebrew sentence **plus the code**, never an empty box.
3. Callsigns, frequencies, units, acronyms (M17, HD LIVE, GPS, TX, RX), paths and hashes are isolated as LTR runs (`<bdi>` or `dir="ltr"` on the web, `U+2066…U+2069` where Qt or Telegram need it). Commands are shown in their own LTR block.
4. One term per concept. S4 keeps the shared glossary from the existing `he.ts`; the daily menu is **קשר, הודעות, מיקום, הגדרות**.
5. Safety and recovery texts are reviewed by the owner before release.
6. **Standalone is temporary and says so** (decision S3-6): "עצמאי עד להפעלה מחדש", or "עצמאי זמני" where the room is short. This is the operator's *choice*;
   the role in force stays "עצמאי", because Automatic without a gateway is also עצמאי. No text says that the choice is saved.

## Acceptance criteria

| ID | Criterion | How |
|---|---|---|
| HE-1 | No user-visible English sentence in a FP3.1 screen (allow-list for rule 3) | catalog test per surface; radio: the existing all-strings host test |
| HE-2 | Every key has Hebrew; no fallback to English | key parity test |
| HE-3 | Radio: every string fits its row in every font used at 240×320, or is cut at a character boundary with a visible mark; no string cut in a safety dialog | `uiSim` gallery and the fit trace (`GFX_FIT_TRACE`) |
| HE-4 | Radio: every code point has a glyph, including punctuation and digits, in each font | glyph coverage test |
| HE-5 | Mixed lines (`SHAHAR-1: בסדר 73`, `433.475 MHz`, `-105 dBm`, `85%`) keep their order | screenshot set, radio and web |
| HE-6 | Web and Studio: RTL layout, mirrored navigation and icons with direction; maps and charts keep their axes | browser screenshots at phone and desktop width |
| HE-7 | Messages typed on one side arrive byte-identical (UTF-8) on the other; byte limits count bytes, not letters | round-trip test |

## Removing languages from dedicated builds

Measured: `HE_COMPACT` saves 19,456 B; repeated English strings are about 1,620 B. **The size of the whole English catalog is not
measured.** S3 measures it before proposing removal, and checks that no error path, crash report or recovery screen has only
English text. Removal never touches stored, typed, sent or received text, which stays UTF-8.
