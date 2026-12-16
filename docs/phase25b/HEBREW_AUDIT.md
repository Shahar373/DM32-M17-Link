<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: Hebrew audit

Evidence: **SIMULATION** (uiSimPreview built with `UI_LANG=he UI_LANG_DEFAULT=he`, 240x320). Every screen below is in
the gallery in Hebrew, dark and light.

## Screens checked

| Screen | Result |
|---|---|
| Home, every state | Labels right-aligned; callsigns and numbers left-to-right inside the line; the VFO row now aligned like the channel row (KI-25.1-2 fixed) |
| M17 screen | Title "M17", rows in Hebrew, values ("קול 3200") aligned |
| Chats, Everyone | Space after a Latin sender kept (KI-25.1-4 fixed); `m17a_layout=0` |
| Conversation, information, actions | As Phase 19B; mixed Hebrew/English bubbles keep their order |
| Write, editor | Hebrew input layout A, byte counter |
| Quick replies | Hebrew and English replies in one list |
| Search | Hebrew preview cut on its starting side (KI-25.1-5 fixed); sender and age kept |
| Settings, Display, Location | Unchanged |
| Boot screen A, B | "M17 LINK", "Preview 1", "RadioFoundry" are names and stay Latin in both languages |
| Boot screen C (option) | English labels (Firmware, Base, Build, Codec 2, Radio): a technical screen, not the default |

## Open items

| Item | Status |
|---|---|
| KI-25.1-3: a Hebrew channel name is cut at 8 letters | Not a display defect: the codeplug holds 16 bytes for a name, 2 bytes a Hebrew letter. A longer name needs a codeplug change, outside this phase. |
| "TX" in the codec chip | Kept as an untranslated abbreviation, as on the radio's other screens |
| Boot concept C in Hebrew | Would need 5 keys; left English because C is not the default |

## Translation cost

No new translation key. The M17 screen reuses existing keys (`M17A_V2_TITLE_CHATS`, `M17L_ROW_COMM_MODE`,
`M17A_V2_TITLE_QR`, `M17A_ROW_STATIONS`, `M17A_ROW_LINKQ`, `M17A_TITLE_MSGS`, `M17L_TITLE_APPS`, `M17L_VALUE_*`,
`M17L_TOAST_MODE_*`, `HUB_VALUE_NEW`, `HINT_BACK`). The home's new texts reuse Phase 25A keys. The translation
tables hold only keys an image uses, so images without the Preview switches are not affected
(`tests/home-e3/test_uses_only_existing_keys` checks that E.3's keys exist in `he.po`).
