<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: E.3 screen layout (240x320)

Rows measured on the native render `e3_en_dark_01_m17_idle.png` and `e3_en_dark_15_host.png`
([gallery](../development/ui-previews/phase25a/)). SIMULATION. Fonts at 240 px: tiny 6x12, small 8x16, medium 12x24,
large (RadioFoundry's largest digits).

```
 y    ┌────────────────────────────────────────┐
   0  │IDLE│M17              ▂▄▆ [███] 84%      │  status strip (RadioFoundry, unchanged)
  20  │Local repeaters            12:35 UTC 3/16│  tiny: zone | clock (GPS fix only), position
  40  │453.625 MHz                   +0.600     │  large: frequency; tiny: MHz, TX, offset
  72  │COUNTY DMR                               │  medium: channel name (VFO: small, TX side)
  93  ├────────────────────────────────────────┤  1 px rule
  96  │[M17] CAN 3  V 3200  →ALL                │  small: mode tag and parameters
 116  │Host Linked  RX 1250  TX 0               │  tiny: status (slot kept when empty)
 129  ├────────────────────────────────────────┤
 134  │RSSI  Receiving                 -78 dBm  │  tiny: label, state word, value
 149  │■■■■■■■■■■■■■□□□□□□□                     │  20 segments, 10 px high
 160  │-120     -100      -80       -60         │  tiny: scale (TX: "2:57 left of 3:00")
 177  ├────────────────────────────────────────┤
 182  │Last heard 4X1ABC                5s ago  │  tiny label, small callsign, tiny age
 197  │Average from 4X1ABC  -85 dBm  2/250 lost │  tiny (only with link-quality data)
 211  ├────────────────────────────────────────┤
 215  │Messages  1 new                          │  tiny header (green when unread)
 230  │From 4X1ABC                      5s ago  │
 245  │(message text, own direction)            │  small
 258  │  ... free, or RadioFoundry's M17 call lines while receiving
 304  │Hold OK save               Back undo     │  hint bar (RadioFoundry, unchanged)
 320  └────────────────────────────────────────┘
```

## Rules

| Rule | Detail |
|---|---|
| Fixed order | Place, frequency, name, mode, status, meter, last heard, messages |
| Fixed meter position | The status row's slot is always kept, empty or not, so the meter and everything below it never move when the host link comes and goes. |
| A section that does not fit is left out whole | `draw_e3()` checks each section against `bottom` (hint bar, or the call lines) and stops. No section is drawn half. |
| Items that do not fit are left out whole | The mode row adds items left to right and drops an item that would cross the edge. No item is cut. |
| Long text | Names: truncated by the font fit with an ellipsis. Channel names are stored in 16 characters, so a 16-character name fits in the medium font. Messages: one line, ellipsis. |
| Hebrew | Labels at the right, values at the left: the place row, meter label, last heard and messages mirror. Numbers, frequencies and callsigns are never reversed. |
| Receiving | RadioFoundry's call lines (caller, destination, CAN, type) stay at the bottom. E.3 draws only what fits above them: in practice up to the messages header. |
| Smaller screens | Below 240x240 E.3 declines and RadioFoundry draws (checked in `run-m17l-home-e3` at 160x128). |

## Empty and fallback layouts

| Case | Shown |
|---|---|
| No clock | Place row without time |
| No zone | "-" |
| Empty channel name | "CH n" in gray |
| VFO | "VFO A" in amber; name row: "TX 147.660 MHz", "Shift Off" or "RX only" |
| No RSSI reading | "-- dBm", outlined empty segments |
| Receiver asleep (battery save) | "Power saving", empty segments |
| Nobody heard | "Last heard  Nobody yet" |
| No link-quality data | No "Average" line |
| No messages | "Messages" / "No messages yet" |
| Build without M17 apps | No last heard and no messages section |
