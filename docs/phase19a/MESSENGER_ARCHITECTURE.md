# Phase 19A: messenger architecture

Evidence labels: **HOST** (C tests on the build machine), **SIMULATION** (RadioFoundry's host simulator running the
radio's own UI code), **SYNTHETIC** (made-up messages). Nothing in Phase 19A ran on a radio (HARDWARE: none).

## Layers

```
 radio keys ──► core/m17link/m17link_ui.c   (our file, firmware/rf_tree/; screens, #if CONFIG_M17LINK_MSG_V2)
                  │  Phase 11 screens: Messages, Read, Conversations, Sent, Write, Quick, keypad editor (unchanged)
                  │  Phase 19A screens: Chats, Chat, Message info, Message actions, Chat menu, Confirm, Search,
                  │                     Quick replies, Quick reply preview
                  ▼
               firmware/apps/m17l_conv.[ch] (new, portable C, no RadioFoundry headers)
                  │  conversations, the eight delivery states, local state (favorites, filter), management, search,
                  │  quick reply helpers, local-state image, storage interface
                  ▼
               firmware/apps/m17l_msgr.[ch]  (Phase 11-12 messenger store; one addition: m17l_msgr_mark_unread)
                  │  inbox 12, sent 8, quick replies 8, states QUEUED/SENDING/SENT/DELIVERED/FAILED, why codes
                  ▼
               m17l_apps ops (send_packet, own, now_ms) ──► RadioFoundry radio core (unchanged)
```

- **The view model (`m17l_conv`) reads the store and changes only local fields.** It changes read marks, its own
  favorites and filter, and deletes messages. It never calls `send_packet`. Every management test in
  `tests/messenger-ui` checks that the fake radio's send counter does not move. In the simulator, every flow checks
  `expect:m17a_sends` the same way.
- **Sending is where it was.** There are two paths, and both are an explicit operator action on a screen that shows
  the text and the destination:
  - Write's **Send** row.
  - The Phase 11 **Send again** action, now also offered as a row of the message actions.
  - Quick replies and Reply open Write with the text and the destination filled in. They do not send.
- **No protocol, transport or gating change.** No wire format, ACK, packet type, modem behavior, channel access, TX
  guard or CSMA code was changed. The overlay touches only UI files, the feature switch and the simulator.
- **The legacy screens stay.**
  - The Messages rows are unchanged: Write, Quick, Sent, Stations, Settings, the inbox, Conversations, Notifications.
  - `#` on Messages opens the Chats. Messages had no `#` action before.
  - The Chats menu has "Classic conversation list", which opens the Phase 11 Conversations screen.

## Feature switch and overlay

| Item | Where |
|---|---|
| `CONFIG_M17LINK_MSG_V2` (off by default) | `config/features.mk`, `core/config.h` (overlay 0900). Requires `MSG_UX` and `QUICK_EDIT` (build error otherwise). |
| On in profiles | **m17link-experimental only**: `firmware/scripts/build_profiles.sh` `$MSG_V2` on the experimental line (`M17LINK_MSG_V2=` builds without it). Integration, lean and lean-net take `UI3_EXP` but not `$MSG_V2`, so the Chats are off there. Daily is byte-identical before and after (684,104 B). |
| Screen ids | `core/ui/ui_nav.h`: `SCR_M17A_CHATS`, `CHAT`, `MINFO`, `MACT`, `CACT`, `CONFIRM`, `SEARCH`, `QR`, `QPREV`. |
| Registration | `core/ui/ui_menus.c` (externs and the screen table). |
| `ui_wrap_line` | `core/ui/ui_screens.c/.h`: exports the existing static `wrap_line` (no behavior change). |
| Simulator | `tests/host/Makefile` adds `M17L_MSG_V2` (default 1) and `M17L_CONTACTS` (default 0, so the older galleries stay as they were). `tests/host/sim/m17l_apps_sim.c` adds the commands `send`, `voice`, `notime`, `quick` and `clock`, and the expect keys `m17a_sent`, `m17a_quick_used`, `m17a_cv_*` and `m17a_layout`. `sim/ui_sim.c`: under V2, the simulator's M17 contacts use real M17 addresses. |
| Strings | `core/ui/lang/he.po`: 118 new keys, every one translated. |

Overlay range **0900**: 0700 and 0800 are left to the parallel Phase 18A and 19B sessions. The overlay is generated
from a tree with 0001-0601 applied, and it applies with `git apply --check` to the pinned PR tree after them.

## Screens and keys (DM-32: Up, Down, OK, Back, `*`, `#`, digits; no Left/Right)

| Screen | OK | `#` | Other |
|---|---|---|---|
| Messages | (rows as before) | **Chats** | |
| Chats | open the chat | menu (chat rows + general rows) | `0` next filter; Up/Down |
| Chat | message information (on the draft: Write) | message actions (on the draft: chat menu) | Up/Down between messages |
| Message information | message actions | message actions | Up/Down scroll |
| Message actions / chat menu / confirmation / search / quick replies | the row | quick replies: change (Phase 11 actions) | |

`*` stays quick settings on every screen, as it is in RadioFoundry. `*` belongs to the framework (ui_app.c) and was
not taken over.

## State that lives where

| Data | Kept in | Survives |
|---|---|---|
| Messages, read marks, quick replies | `m17l_msgr_t` (Phase 11) | What Phase 11 kept: RAM, plus the existing save image where a build saves it (lean: `M17L_APPS_NO_PERSIST` in the simulator). |
| Favorites (messages, chats, quick replies), filter | `m17l_conv_state_t cs` (static, 106 B) | Nothing: **volatile** until Phase 18A (STORAGE_INTERFACE.md). |
| Draft | the Phase 11 `d_dst` / `d_text` | Navigation; lost at power-off. |
| Name cache (8 names) | static, 200 B | Dropped when the codeplug changes. |

## Stack discipline

All buffers of the new screens are static (`v2_line`, `v2_disp`, `body_text`, the row arrays). The UI task's
worst path is unchanged: `make stack-check` reports 1464 B deepest and 628 B free on experimental (V2 on), and 1452 B
and 640 B on lean with V2 on as a test, the same as before (MEMORY_REPORT.md).
