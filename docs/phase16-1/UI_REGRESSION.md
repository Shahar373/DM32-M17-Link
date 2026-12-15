<!-- SPDX-License-Identifier: MIT -->
# UI regression (Phase 16.1E)

**Kind: SIMULATION.** Every result and picture comes from RadioFoundry's own UI code, built for the host simulator
(uiSim, `tests/host` target `m17lReasonsHe`) with each profile's top-level switches. The radio's screen was not
photographed, and nothing here is hardware verified.

- Gallery (offline, no script): [docs/development/ui-previews/phase16-1/index.html](../development/ui-previews/phase16-1/index.html)
- Data: [results.json](../development/ui-previews/phase16-1/results.json) (each scenario's script, checks, final screen name)
- Generator: `python3 tools/firmware-validation/ui_gallery.py` (needs a RadioFoundry tree with the overlays applied;
  by default `firmware/_work/pr-ui`, a copy so it does not race a firmware build)
- Source commit of the firmware code: `1c714d3`. Phase 16.1 changed no UI source, so the pictures also show the
  baseline UI.

## 1. Scenarios

17 scenarios, each in English and Hebrew, for `m17link-integration`, `m17link-lean` and `m17link-lean-net`: **102 runs,
102 passed.** A run passes when the simulator exits 0, so every `expect:` check in it held.

| # | Scenario | Check |
|---|---|---|
| 01 | Home on an M17 channel | runs |
| 02 | Hub | runs |
| 03 | Messages, empty inbox | `screen=m17a-msgs` |
| 04 | Messages with Hebrew and English messages | `screen=m17a-msgs` |
| 05 | Conversation with a long mixed English/Hebrew message | `screen=m17a-thread` |
| 06 | Inbox with 25 messages (the store's limit) | `screen=m17a-msgs` |
| 07 | Compose (quick list) | runs |
| 08 | Send failure: channel busy | `m17a_why=busy` |
| 09 | Send failure: TX inhibit | `m17a_why=inhibit` |
| 10 | Send refused: not on an M17 channel | runs |
| 11 | Delivery detail of a broadcast | `screen=m17a-read` |
| 12 | Low battery warning | runs |
| 13 | Home with a GPS fix | `gps=3` |
| 14 | Home, GPS searching | `gps=2` |
| 15 | Back from a nested Messages screen to Home | runs |
| 16 | Tools menu | runs |
| 17 | Link quality of a station | `screen=m17a-linkq-station` |

Scenarios marked "runs" have no screen assertion. They are captured for review. The navigation rules (Back one
level up on every screen, no dead-end Tools row, Hub 8 opens M17 messages) are checked by the menu audit below.

## 2. Menu audit

`tools/memory/menu_audit.sh` (`m17lMenuAudit --check`):

| Profile | Screens walked | Navigation checks |
|---|---:|---|
| integration | 79 | passed |
| lean | 73 | passed |
| lean-net | 74 | passed |

The counts match the earlier audits (integration 79, `docs/phase11/HEBREW_LOCALIZATION.md`; lean 73,
`docs/development/RADIO_MENU_AUDIT.md`).

## 3. Layout check

`uiSim --layout 240x320` draws every screen it knows (about 1,860 screen and theme combinations) and reports text
that is cut by its box, under an overlay or invisible. It ran for each profile and language. The findings are recorded
in `results.json` (`distinct_findings`, `m17_findings`), and they are the same in every run:

| Finding | Screens | Owner | Class |
|---|---|---|---|
| "LINK" and "M17" touch on the boot splash | boot, stub entry | M17Link splash (designed as one word mark) | B, cosmetic |
| Mode chip text ("M17", "V 3200", "DMR", "FM") invisible in the high-contrast theme | home screens | RadioFoundry theme colors; M17Link's chip uses the same style as DMR and FM | B, upstream |
| "Band scope (RX only)" shortened in the middle | M17Link status screens (integration only) | M17Link apps menu label | B, cosmetic |
| `incoming-call: unknown key t3` | layout script of one upstream screen | RadioFoundry simulator script | B, upstream test fixture |

None is new in Phase 16.1 (no UI source changed). They are listed in [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## 4. What a person still needs to check on a radio

Readability in sunlight, the font's look on the real panel, key feel, and timing. See
[HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md) B1-B2.
