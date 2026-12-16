<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: mode information row

One row under the channel name: a square mode tag (gray fill, `ui_col.idle`) and the mode's parameters in the small
font, two characters apart. An item that would cross the right edge is left out whole; no item is ever cut.
All values come from `radio_view_t` or the UI services. Nothing on this row changes a setting.

| Mode | Row (rendered, SIMULATION) | Items and sources |
|---|---|---|
| M17 | `[M17] CAN 3  V 3200  →ALL` | CAN `v->m17.can`; codec from the host-link service (`V 3200`, or `V+D 1600` when the radio's own voice mode is 1600 with data); destination `v->m17.tx_dst` |
| M17 1600 + data | `[M17] CAN 3  V+D 1600  →ALL` | as above |
| FM | `[FM] 25k` rendered; `T/R 88.5` from the code (the simulator channel has no tone) | bandwidth `25k` / `12.5k`; tones only when set: `T/R` when TX and RX tones match, else `T ...` and `R ...` (CTCSS or DCS, `sb_tone`) |
| DMR | `[DMR] CC1  TS1  TG 3100  USA` | color code and slot (the live call's while active, else the channel's); `TG n` or a private ID; the target's name in gray when it is not just the number |
| Air band | `[AM] Air Band AM  SQ5  RX only` | the chip words RadioFoundry uses (`HOME_CHIP_AIR_BAND_AM`), squelch level, "RX only" in amber (on the VFO the name row says "RX only" instead) |
| Broadcast FM | `[FM] Broadcast FM  RX only` | `HOME_CHIP_BROADCAST_FM` |
| P25, NXDN | `[P25]`, `[NXDN]` | tag only (not in the DM32 profiles) |
| Receive-only channel | `... RX only` | amber, after the mode's items |

## Status row (under the mode row)

| Case | Text | Color |
|---|---|---|
| RX-only build (`CONFIG_M17LINK_RX_ONLY`) | "RX only" | amber |
| Host linked | "Host Linked  RX 1250  TX 0" | white |
| Host TX armed | "Host TX armed  RX 1250  TX 2" | amber |
| Host sending | "... On air" (only when the link reports on-air validly) | |
| None of these | empty slot (kept, so nothing moves) | |

## Data only, host only

The DM32-M17-Link packet data path is the **host's** (a computer speaking M17 KISS over USB). The radio does not send
data on its own. The status row therefore names the host ("Host Linked", "Host TX armed") and shows only the counters
the host link reports. The words "DATA ONLY" are never shown as a radio mode, so nothing suggests the radio is an
autonomous data modem.

## Not added

No new RF or modem function, no new menu, no new key binding. E.3 changes no channel, codec or mode: the codec shown
is set in the existing M17 settings menu.
