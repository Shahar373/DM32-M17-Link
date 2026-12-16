<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: menu structure

Evidence: **SIMULATION**. Key counts were run in uiSimPreview and checked with `expect:screen=` (the counts for the
old paths come from the same simulator, whose Tools and Settings menus Preview leaves as they are).

Keys as the DM-32UV has them (RadioFoundry's `docs/user/23-radios.md` in the pinned tree): **OK** = the green Menu/OK
key, **Back** = the red Back key (held: home), **Up/Down**, **#**, **\***, the number keys. In a numbered list a number
key opens its row.

## Before (Phase 25.1, Lean with E.3 and Messenger V2)

```
Home
└─ OK: Menu
   ├─ 1 Contacts      2 DMR messages   3 Recent   4 Zones   5 Channels
   ├─ 6 Tools
   │   └─ M17 Apps & Link (row 6)
   │       ├─ Messages, Link test, Band scope, Health, Remote TX
   │       └─ M17 mode (row 6)
   ├─ 7 Settings
   └─ 8 M17 messages ─ Messages (inbox, quick replies, stations, link quality ...)
                        └─ #: Chats
```

## After (Preview)

```
Home
└─ OK: Menu
   ├─ 1 Contacts ... 7 Settings        (unchanged)
   └─ 8 M17                            (new screen, m17p-menu)
       ├─ 1 Chats              "N new" when there is unread mail
       ├─ 2 M17 mode           Voice 3200 / Voice + data 1600, toggles in place
       ├─ 3 Quick replies
       ├─ 4 Stations heard
       ├─ 5 Link quality
       ├─ 6 Messages           (the inbox, as before)
       ├─ 7 M17 Apps & Link    (the same screen as Tools > M17 Apps & Link)
       ├─ [8 Audio test]       reserved for Session 2, not built
       └─ [9 Diagnostics]      reserved for Session 3, not built
```

A row is built only when its feature is in the image, so no row leads nowhere. Tools > M17 Apps & Link stays where it
was for users who know it.

## Key presses from the home

| Destination | Before | After | Change |
|---|---|---|---|
| Chats | OK 8 # (3) | OK 8 1 (3) | = |
| Messages (inbox) | OK 8 (2) | OK 8 6 (3) | +1 |
| M17 mode | OK 6 Up OK Up OK (6) | OK 8 2 (3) | **−3**, and the value is shown |
| Quick replies | OK 8 Down OK (4) | OK 8 3 (3) | −1 |
| Stations heard | OK 8 Down×3 OK (6) | OK 8 4 (3) | **−3** |
| Link quality | OK 8 Down×7 OK (10) | OK 8 5 (3) | **−7** |
| M17 Apps & Link | OK 6 Up OK (4) | OK 8 7 (3) | −1 |
| Contacts | OK 1 (2) | OK 1 (2) | = |
| GPS / Location | OK 7 5 (3) | OK 7 5 (3) | = |
| Display | OK 7 2 (3) | OK 7 2 (3) | = |
| Language | OK 7 2 Up OK (5) | OK 7 2 Up OK (5) | = |
| Sound (audio) | OK 7 1 (3) | OK 7 1 (3) | = |
| Device information (About) | OK 7 Up×3 OK Down OK (8) | the same (8) | = |

The inbox costs one more press because the M17 screen comes first. Everything else on the M17 side is at most three
presses.

## Back and Cancel

| Key | Everywhere in the new screen and the screens it opens |
|---|---|
| Back | one level up. From the M17 screen: the menu. A second Back: the home (`menu_back`) |
| Back held | the home, from any depth (`menu_longback`), also from a discard question |
| Back on a discard question | cancels the question and returns to the editor: the text is kept |
| # on the M17 screen | nothing (no actions) |

The hint row of the M17 screen reads "Back". `test_repeated_transitions` enters and leaves the M17 screen and four of
its screens 200 times and checks that the stack returns to depth 0 each time. The stress campaign ends every chunk by
pressing Back four times and then holding it, and checks depth 0 ([TEST_RESULTS.md](TEST_RESULTS.md)).

## Reserved integration points

The M17 screen is a table of rows in `firmware/rf_tree/core/m17link/m17link_m17menu.c` (`mm_built`, `mm_entry`, `mm_item`, `mm_select`). Each
session adds one row there, under its own switch, when its module lands:

| Row | Owner | Switch (proposed) | Opens |
|---|---|---|---|
| Audio test | Session 2 | `CONFIG_M17LINK_AUDIO_TEST` | Session 2's screen |
| Diagnostics | Session 3 | `CONFIG_M17LINK_DIAG_SCREEN` | Session 3's screen |

They are not built in this branch, so the production image has no item without a function. The concept picture is
`concept-reserved_*.png` in the gallery, marked CONCEPT.

## Pictures

[nav_map.html](../development/ui-previews/phase25b/nav_map.html): the map above with the real screens.
