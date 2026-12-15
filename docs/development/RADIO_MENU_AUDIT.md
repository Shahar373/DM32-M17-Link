<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# DM32 radio menu audit (Session 3, UI-1 and UI-11)

This audit lists every menu screen the DM32 daily image (`m17link-daily`) shows, what each entry does, and what we
changed. It comes from a walk of the real menu code in the host simulator, built with the DM32 daily feature set (the
`CONFIG_*` values in `build/m17link-daily/flags`). Nothing in it is hand-copied from screenshots.

- Tool: `firmware/rf_tree/tests/host/m17lMenuAudit.c` (target `make -C tests/host m17lMenuAudit`, overlay 0202).
  The tool presses only OK and Down. It lists screens that write the codeplug or reset the radio but does not
  enter them. *Phase 16.4 (IR-19A-6):* it also presses `#` (the context key) on each screen and walks a screen that
  opens, so the quick-action menu and, with Messenger V2 (`m17link-experimental` only), the Chats are reached. A step
  that asks the simulator for a transmission, a send, a radio check, a call alert or a codeplug write is reported and
  not followed; one reached through `#` fails `--check`. `tools/memory/menu_audit.sh` runs integration, lean, lean-net
  and experimental (SIMULATION; Phase 16.4: 81 / 75 / 76 / 83 screens at depth 6, of which 2 / 2 / 2 / 4 through `#`;
  the OK-only paths are unchanged). CI runs it in the `messenger-ui` job. The counts in the tables below are the
  Session 3 walk.
- Raw output: [before](ui-previews/session3/audit/menu_before.txt) (`M17L_MENU=0`, 67 screens) and
  [after](ui-previews/session3/audit/menu_after.txt) (`CONFIG_M17LINK_MENU=y`, 73 screens).
- Simulator limits: there is no GPS fix, no M17-capable modem flag (`UI_FEAT_M17`) and no RF. Rows that depend on
  those show the simulator's answer ("No GPS on this radio", "M17: not on this radio"). The real radio answers from
  its own capabilities. Those rows are marked "runtime" below.

Classification key: KEEP, HIDE (left out of this build), MOVE, RENAME, MERGE, ADVANCED (kept, for experienced
users), UNSUPPORTED (shown, but the build or radio cannot do it), REMOVE_CANDIDATE (proposed, not done).

## Key findings

| # | Problem | Where | Severity | Action (overlay 0202) |
|---|---|---|---|---|
| 1 | M17 messaging, the project's main data feature, is four levels deep. | Hub > Tools > M17 host link > Messages | High | MOVE: Hub row 8 "M17 messages", with an unread count. Two key presses from Home (OK 8). |
| 2 | Three Tools rows open a page that only says "not in this build". These are dead ends. | Tools > Hotspot, USB network, Single-freq repeater | High | HIDE when `CONFIG_HOTSPOT`, `CONFIG_USB_NETWORK` or `CONFIG_SFR` is off. The other tools keep their numbers. |
| 3 | "M17 host link" holds messages, link test, band scope, health and the codec. The name points only at the PC. | Tools row 0, screen title | Medium | RENAME: "M17 apps & link" (row), "M17 Apps & Link" (title) |
| 4 | The codec row is named "My voice codec" and shows "1600+data" / "3200". Users can't tell this is the comm mode. | M17 apps > row 6 | Medium | RENAME: "M17 mode": "Voice 3200" / "Voice + data 1600". The default (3200) and the readiness gates are unchanged. |
| 5 | The write screen has two rows named "Send": the route and the action. | M17 messages > Write message | Medium | RENAME: the route row is "Deliver", with "Now, as data" or "With my next PTT". |
| 6 | Hub "Messages" sits beside "M17 messages". Without APRS it holds DMR messages only. | Hub row 2 | Low | RENAME: "DMR messages" when the M17 row is there and APRS is off. |
| 7 | Language shows Español, Français, Italiano and Chinese dimmed, each saying "Not in this build". | Settings > Display > Language | Low | KEEP (RadioFoundry's choice: it shows what other builds have). REMOVE_CANDIDATE if Shahar prefers. |
| 8 | "Voice prompts" is listed, but OK only says "not in this build". | Settings > Sound | Low | KEEP for now. REMOVE_CANDIDATE. |
| 9 | APRS is listed in a build without APRS. It opens position beacons (DMR position), and the row is dimmed. | Tools row 8 | Low | KEEP, since its screen works (position beaconing). Rename proposal: "Position beacons" (decision for Shahar). |
| 10 | "Band scope (RX only)" is cut off on 240 px ("Band scop…RX only) Off (trial)"). | M17 apps row 3 | Low | REMOVE_CANDIDATE for the parenthesis. The label belongs to Session 2's app, so this is a request to S2. |
| 11 | The Radio health rows answer OK with "Nothing to open" (a read-only list). | M17 apps > Radio health | None | KEEP. Read-only by design. |

The walk found no screen without a way back. `m17lMenuAudit --check` presses Back on all 73 screens and confirms
Back goes one level up (an unsaved contact asks to discard first). It also confirms that no Tools row is an
information page. The check passes with the switch on and off.

## Inventory, DM32 daily image (after overlay 0202)

Depth counts from Home (0). "Field" marks RadioFoundry's field-use screens, which must be reachable within 3 levels.
Source: `core/ui/ui_menus.c` unless noted. The handler is the screen definition's `.select` or `.key`.

### Hub (depth 1, OK from Home; `hub_screen`, field)

| Row | Entry | Opens | Source / handler | Feature | Class |
|---|---|---|---|---|---|
| 1 | Contacts | contacts (2) → contactedit (3) | `hub_select` → `SCR_CONTACTS` | DMR contacts | KEEP |
| 2 | DMR messages (was "Messages") | messages (2) | `SCR_MESSAGES` | `CONFIG_DMR_SMS` | RENAME |
| 3 | Recent | recent (2) | `SCR_RECENT` | calls heard | KEEP |
| 4 | Zones | zones (2): pick a zone, Create New Zone, VFO | `SCR_ZONES` | zones | KEEP |
| 5 | Channels | channels (2) → channel (3, 18–22 rows) | `SCR_CHANNELS` | `CONFIG_CHANNEL_LIST`, `CONFIG_CHANNEL_EDIT` | KEEP |
| 6 | Tools | tools (2) | `SCR_TOOLS` | | KEEP |
| 7 | Settings | settings (2) | `SCR_SETTINGS` | `CONFIG_UI_SETTINGS` | KEEP |
| 8 | M17 messages (new) | m17a-msgs (2) | `SCR_M17A_MSGS` (`core/m17link/m17link_ui.c`) | `CONFIG_M17LINK_APPS` | MOVE (new shortcut) |

### Tools (depth 2; `tools_screen`, field). Numbers stay the same in every build

| Key | Entry | Opens | Feature (daily) | Class |
|---|---|---|---|---|
| 1 | Scan | starts scanning in place ("Scanning this zone") | `CONFIG_SCAN` | KEEP |
| 2 | Position | GPS status (gps) | `CONFIG_GPS_SKY`, runtime GPS | KEEP (runtime) |
| 3 | Hotspot | information page: "not in this build" | `CONFIG_HOTSPOT=n` | HIDE |
| 4 | USB network | information page: "not in this build" | `CONFIG_USB_NETWORK=n` | HIDE |
| 5 | Single-freq repeater | information page: "not in this build" | `CONFIG_SFR=n` | HIDE |
| 6 | Roaming | roaming (7 rows: roam in zone, roam now, lock site, site survey, beacon interval and length, wake probe) | `CONFIG_DMR_ROAMING` | ADVANCED |
| 7 | Diagnostics | diag | `CONFIG_DIAG` | ADVANCED |
| 8 | APRS (dimmed) | aprs (5 rows: send position now, automatic beacons, interval, SmartBeaconing, NMEA on USB) | `CONFIG_APRS=n`; DMR position | KEEP (rename proposed) |
| 0 | M17 apps & link (was "M17 host link") | m17link (3) | `CONFIG_M17LINK_KISS` | RENAME |

### M17 apps & link (depth 3; `m17link` screen, `ml_select`)

The screen starts with the link state (host, port, host TX, RX/TX counters), then:

| Row | Entry | Opens / action | Source | Class |
|---|---|---|---|---|
| 1 | Messages | m17a-msgs (4) (also Hub 8) | `m17link_ui.c` `ml_select` | KEEP |
| 2 | Link test | m17a-linktest (4): peer, packets, interval, bytes, "Start test (transmits)", answer, clear | `m17link_ui.c` | ADVANCED |
| 3 | Band scope (RX only) | m17a-scope (4), "Off (trial)" | `CONFIG_M17LINK_SCOPE` | ADVANCED |
| 4 | Radio health | m17a-health (4): 17 read-only values | `m17link_ui.c` | ADVANCED |
| 5 | Remote TX | m17link-remote (4): "No" is the default and is focused first | `CONFIG_M17LINK_TX_GUARD` | KEEP (TX protection, unchanged) |
| 6 | M17 mode (was "My voice codec") | toggles Voice 3200 ↔ Voice + data 1600, with a toast | `CONFIG_M17LINK_C2_1600`, `ui_svc_m17link_codec` | RENAME |

Not exposed on the radio: Data Only (type 1 DATA ONLY exists only in the KISS CLI, commit 8d7c583). See
SESSION3_REQUESTS.md.

### M17 messages (depth 2 from the Hub, 4 from Tools; `SCR_M17A_MSGS`)

| Row | Entry | Opens | Class |
|---|---|---|---|
| — | header: "Inbox N, unread N", "Kept until power-off (RAM)" | | KEEP |
| 1 | Write message | m17a-write: To, Text, Deliver (was a second "Send"), Ask for a receipt, Send | RENAME (one row) |
| 2 | Quick message | m17a-quick: 10 Hebrew replies (Hebrew build) and 8 stored | KEEP (Hebrew added in 0200) |
| 3 | Sent | m17a-sent: delivery states as the messenger reports them | KEEP |
| 4 | Stations heard | m17a-stations | KEEP |
| 5 | Sharing and receipts | m17a-settings | ADVANCED |

### Settings (depth 2; 12 groups, `group` screens at depth 3)

| Group | Rows (daily) | Notes | Class |
|---|---|---|---|
| Sound | 11 (key tones … message tone) | "Voice prompts: not in this build". Vibrate is hidden (`CONFIG_VIBRATE=n`). | KEEP; voice prompts REMOVE_CANDIDATE |
| Display | 9 (brightness … language) | Language: four dimmed languages, "Not in this build" | KEEP |
| Talk & listen | 12 (reply window … dual watch delay) | SFR rows hidden by RadioFoundry (`CONFIG_SFR=n`) | KEEP |
| Privacy | 2 (key type, key) | "Pick a key type first" | KEEP |
| Location | 7 (GPS requests … send position) | runtime GPS answers | KEEP (runtime) |
| Connections | 8 (hotspot allowed … data services) | "Hotspot allowed" with `CONFIG_HOTSPOT=n` | KEEP (row belongs to RadioFoundry; HIDE candidate) |
| Power saving | 3 | | KEEP |
| Keys | 9 (long press, repeat, Up/Down on Home, SK1–SK3 and holds) | see the keys table | KEEP |
| Key lock | 2 | | KEEP |
| My radio | 3 (DMR ID and name, About, M17 callsign) | the M17 callsign is runtime (`UI_FEAT_M17`) | KEEP |
| Signaling tones | 9 (+ sig-chain editors) | | ADVANCED |
| Advanced | 5 (About, Codeplug, Diagnostics, Factory reset, Crash log) | factory reset asks to confirm (not entered by the walk) | KEEP |

Duplicates: About (My radio and Advanced) and Diagnostics (Tools 7 and Advanced) are both RadioFoundry's choice,
reached from two natural places. KEEP. MERGE gives no gain.

## Before and after

| Measure | Before (0202 off) | After (0202 on) |
|---|---|---|
| Screens reachable from Home | 67 | 73 (M17 messages screens now also under the Hub) |
| Key presses, Home → M17 inbox | 4 (OK, 6, 0, OK) | 2 (OK, 8) |
| Key presses, Home → quick reply list | 6 | 4 (OK, 8, Down, OK) |
| Tools rows that are dead ends | 3 | 0 |
| Rows named "Send" on the write screen | 2 | 1 |
| Flash (m17link-daily, Hebrew on) | 670,644 B | 670,792 B (+148 B) |
| RAM | 182,208 B | 182,208 B |
| UI task stack free (static check) | 416 B | 416 B |

Screenshots: [ui-previews/session3/index.html](ui-previews/session3/index.html).

## Buttons and shortcuts (UI-11)

From `boards/dm32/board.c` (key map: short press, then long press) and the simulator's key map K.

| Key | Short | Long | Notes |
|---|---|---|---|
| Green | Select (OK) | Select | |
| Red | Back | Back | long Back on Home locks the keypad (`board.lock_on_back`) |
| Up / Down | navigate | navigate (repeat) | on Home: channel, per Settings > Keys > Up/Down on Home |
| Left / Right | navigate | user actions 1 and 4 | Home keys (zone or channel) |
| * | Quick settings | | types a space in text entry |
| # | Context (actions on the station or talkgroup) | | on M17 messages: reply |
| 0–9 | digits, numbered rows | | Hub 1–8, Tools 1–9 and 0 |
| SK1 | Monitor | Monitor | assignable in Settings > Keys |
| SK2 | A/B | user action 2 | assignable |
| PTT | talk | | TX authorization, inhibit and the host TX guard are unchanged |

Findings: there are no conflicts. No key opens M17 messages from Home in one press. The proposal is to put "M17
messages" on an assignable side-key action (SK hold), which needs a new `ACT_` value in RadioFoundry's action list
(`core/input`). We did not do that in this session, because it changes the input layer. It is listed as a decision
for Shahar.
