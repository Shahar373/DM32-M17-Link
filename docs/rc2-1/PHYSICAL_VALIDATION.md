<!-- SPDX-License-Identifier: MIT -->
# RC2.1 physical validation checklist (operator only)

Nothing here was done by an agent. Use the operator's normal procedure for loading a preview image. Use a dummy load
or the operator's licensed setup for anything that transmits.

| # | Check | Pass when |
|---|---|---|
| 1 | Boot, home screen | Handheld home is the same as in RC2; no reset in 10 minutes idle |
| 2 | Main menu | OK shows 1–9; each number opens its entry; Back returns |
| 3 | Radio submenu | Zones, Channels, Recent, DMR messages and M17 open; the zone/VFO value matches the radio |
| 4 | Location | Opens the GPS screen; with no fix, no position is shown |
| 5 | Receive two M17 messages at different signal levels | Each message's details show its own level, which differs from the other |
| 6 | Receive the same message twice | One entry; its level does not change |
| 7 | Message inside voice | Details say it was not measured per message |
| 8 | Restart, open an old message | "Reception: not recorded" |
| 9 | Send with receipt from a second radio | Attempts on air and Receipt after are plausible (stopwatch) |
| 10 | Link Quality list and station page | Stations heard appear; values never measured show UNKNOWN; remote reception shows "not in the protocol" |
| 11 | Diagnostics → counters | Counts rise with traffic; none go down without a restart |
| 12 | Gateway and PC roles | The role panel shows the host link and the TX state; TX inhibit shows as inhibited |
| 13 | PTT priority | PTT keys up from every new screen; emergency and TX inhibit behave as in RC2 |
| 14 | Hebrew | Menus, Link Quality, counters and message details are readable, with no clipped labels |
| 15 | Stack and heap | Debug-link `m17_stack` view after 30 minutes of mixed use: no task below its floor; record the heap minimum free |
| 16 | RSSI timing | The level on a message matches the meter during that transmission (±3 dB) |
| 17 | Home screen in daylight and at night | Navy bars, grey text and the 6x12 rows are readable at arm's length; no clipping |
| 18 | Status bar during a call | Green RX only while the squelch is open; red TX only while the radio transmits (not on a refused PTT, a busy channel or a queued message) |
| 19 | Last RX after a call | The last station keeps its own Last level after the call ends; the live meter shows the channel now |
