<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: home design E.3 architecture

## Selection

`CONFIG_M17LINK_HOME` picks the home design at build time:

| Value | Design | Source | Selected by |
|---|---|---|---|
| 0 | RadioFoundry's own | `core/ui/ui_screens.c` | `m17link-daily` (no M17 home) |
| 1 to 3 | A, B, C | `core/ui/m17l_home.c` | none (simulator gallery only) |
| 4 | D | `core/ui/m17l_home.c` | `m17link-integration`, `m17link-lean`, `m17link-lean-net` |
| 5 | E | `core/ui/m17l_home.c` | `m17link-experimental` |
| **6** | **E.3 Technical** | **`core/ui/m17l_home_e3.c`** | **none.** `tools/home-e3/build_eval.sh` builds it for evaluation. |

No profile, script or default was changed. To try E.3 in a firmware image, the evaluation script swaps the value in
a copy of a profile's variables ([HANDOFF.md](HANDOFF.md) has the command).

## Files

| File | Kind | Content |
|---|---|---|
| `firmware/rf_tree/core/ui/m17l_home_e3.c` | new | The design: rows, meter drawing, last heard, messages. Compiled to nothing unless `CONFIG_M17LINK_HOME == 6`. |
| `firmware/rf_tree/core/ui/m17l_home_e3.h` | new | `m17l_home_e3_rx()`, the receive-time entry |
| `firmware/rf_tree/core/ui/m17l_e3_meter.h` | new | The meter's pure logic (`static inline`): state, raw level, hysteresis. Tested on the host. |
| `firmware/rf_tree/core/ui/m17l_home.c` | changed, 1 line | Its guard excludes 6, so A to E and E.3 never both define `m17l_home_draw()` |
| `firmware/rf_tree/core/ui/m17l_home.h` | changed, comment | Lists 6 |
| `firmware/rf_tree/core/m17link/m17link_ui.c` | changed, 1 guard | `ui_m17a_msg_status()` (the Sent list's words) is compiled for 5 **or 6**. No behavior change. Messaging-owned file: see [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) IR-25A-01. |
| `firmware/overlays/1100-m17link-home-e3.patch` | new overlay | `ui_screens.c`: E.3 above the M17 call lines while receiving. `tests/host/Makefile`: `uiSimHomeE3`, `run-m17l-home-e3`. `tests/host/sim/ui_sim.c`: synthetic tokens `rssi:`, `airam:`, `rxsleep:`, `chname:`. |
| `tests/home-e3/` | new | Meter unit test (C) and pytest wrapper with simulator checks |
| `tools/home-e3/` | new | `build_eval.sh` (firmware builds), `render_gallery.py` (gallery), `measure.sh` + `bench_main.c` (draw time, redraw rows) |

Overlay numbers 1100 to 1109 are reserved for this work. Only 1100 is used.

## Call flow

```
ui_draw_home()                                   core/ui/ui_screens.c (RadioFoundry + overlays)
 ├─ DMR call screen                              → RadioFoundry, unchanged
 ├─ M17 stream being received
 │    top = m17_rx_lines()                       RadioFoundry's caller lines at the bottom
 │    m17l_home_e3_rx(v, s, top)  [overlay 1100] E.3's rows above them, meter green
 ├─ large text option                            → RadioFoundry, unchanged
 ├─ m17l_home_draw(v, s)                         E.3 (6) or A..E (1..5); false = not drawn
 └─ RadioFoundry's default home                  when m17l_home_draw() declines
```

`m17l_home_draw()` declines (returns `false`, so RadioFoundry draws) when:

- the screen is smaller than 240x240 (E.3 is for the 240x320 panel);
- the user is typing a frequency or channel number, monitor or scan is on, or the hotspot owns the screen;
- the radio state is not IDLE, RX or TX;
- an APRS beacon is going out.

So every RadioFoundry screen that matters during an operation (entry, scan, DMR call, APRS TX) is unchanged.

## Drawing

`draw_e3(v, s, bottom)` draws the sections top to bottom and stops before a section that would cross `bottom` (the
hint bar, or the M17 call lines while receiving). Each row function returns the next free `y`.

| Function | Row |
|---|---|
| `draw_place_row` | zone or "VFO A/B"; clock (GPS); position or step |
| `draw_freq_row` | frequency, MHz, TX marker, offset |
| `draw_name_row` | channel name; VFO transmit side |
| `draw_mode_row` | mode tag and its parameters |
| `draw_status_row` | receive-only, host link |
| `draw_meter` | RSSI label, value, 20 segments, scale, or TX timers |
| `draw_heard` | last heard station, age, its average |
| `draw_messages` | header with unread count; newest message either way |

Text goes through `at_start()` / `at_end()`, which place labels at the reading start (right in Hebrew) and values at
the end. Values (frequencies, dBm, callsigns, counts) are always written left to right. Message text goes through the
existing Hebrew shaping (`m17h_utf8_to_display`) and keeps its own direction.

## State and memory

| Item | Size | Lifetime |
|---|---|---|
| `meter_prev` (last lit segment count, for hysteresis) | 1 byte static | whole run |
| `e3_info_t` and text buffers | stack, in `draw_e3` (364 B frame) | one draw |
| Heap | none | |

No allocation, no timer, no task. The home is drawn when RadioFoundry redraws the home. The display driver sends
only the rows that changed ([PERFORMANCE.md](PERFORMANCE.md)).

## Data sources (read only)

| Shown | Source |
|---|---|
| Frequency, name, mode, tones, CC/TS/TG, VFO, AM | `radio_view_t` |
| RSSI, receiver asleep | `v->rssi_dbm` (0 = no reading), `v->rx_sleeping` |
| Zone and position | `v->zone_name`, `v->zone_pos`, `v->zone_size` |
| Clock | `ui_svc_gps_power()`, `ui_svc_position()` (`fix`, `utc_hms`) |
| Codec | `ui_svc_m17link()`: `c1600_built` and `c1600_tx` (the radio's own voice mode, set in M17 settings) |
| Host link | `ui_svc_m17link()` |
| Last heard, average, frames | Messenger station list; `ui_svc_m17_linkq()` |
| Messages, unread, status words | `m17l_msgr_inbox_at()`, `m17l_msgr_sent_at()`, `ui_m17a_unread()`, `ui_m17a_msg_status()` |
| TX elapsed and time-out | `v->tx_elapsed_ms`, `v->tot_s` (as RadioFoundry's TX screen) |
