<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: baseline comparison (D, E, E.3)

Baseline: `develop` @ `9aab6e6`. D is the home of `m17link-integration`, `m17link-lean` and `m17link-lean-net`; E is
the home of `m17link-experimental`. Same uiSim scripts for all three (SIMULATION, SYNTHETIC data). Side-by-side
sheets: `docs/development/ui-previews/phase25a/sheets/compare_*.png`.

## What each design shows

| Item | D | E | E.3 |
|---|---|---|---|
| Frequency | large, left, MHz | large, left, MHz | large, left, MHz, offset at the right, TX frequency while transmitting |
| Channel name | medium, under the frequency | medium, under the frequency | medium, under the frequency; "CH n" when empty |
| Zone and position | yes | yes | yes |
| Mode row | chips: `M17` `V 3200` (`PC` with a host) | the same chips | square tag, then CAN, codec, destination (M17); CC, TS, TG (DMR); bandwidth, tones (FM); AM, squelch |
| Signal level | text "Signal -101 dBm"; RadioFoundry's 10-segment meter while FM is received | text "Signal now -101 dBm" | 20-segment RSSI meter with value and scale, in every mode, receiving or not |
| TX | RadioFoundry's TX screen | RadioFoundry's TX screen | E.3 stays: red "TX", elapsed time, time-out timer |
| Last heard | "Heard 4X1ABC, 5s ago", "Link not reported" | "Heard 4X1ABC, 5s ago", "Average from 4X1ABC: -85 dBm" | "Last heard 4X1ABC  5s ago", "Average from 4X1ABC  -85 dBm  2/250 lost" |
| Messages | "1 new message", sender, age | the same | header with count, newest message either way (from or to), age, text, Sent-list status |
| Host link | `PC` chip | `PC` chip | "Host Linked  RX n  TX m", "Host TX armed" |
| Clock | no | no | GPS UTC time, only with a fix |
| Hebrew | yes | yes | yes, same rules |

## When the design draws

| Radio state | D | E | E.3 |
|---|---|---|---|
| Idle | M17 home | M17 home | E.3 |
| FM receiving | RadioFoundry's home with its meter | RadioFoundry's home | E.3 |
| M17 receiving | RadioFoundry's call lines and channel | same | E.3 above RadioFoundry's call lines |
| TX | RadioFoundry | RadioFoundry | E.3 |
| DMR call | RadioFoundry's call screen | same | same (E.3 declines) |
| Frequency entry, scan, monitor, hotspot, APRS TX | RadioFoundry | same | same (E.3 declines) |

## Cost

| | D | E | E.3 |
|---|---:|---:|---:|
| Flash, lean (B) | 643 596 | 644 128 | 647 200 |
| RAM, lean (B) | 164 584 | 164 584 | 164 584 |
| UI stack free (B) | 640 | 628 | 640 |
| Home draw function frame (B) | 344 | 340 | 16 + 364 |
| Rows changed by an RSSI step, M17 idle | 18 | 16 | 28 |

Details: [MEMORY_REPORT.md](MEMORY_REPORT.md), [PERFORMANCE.md](PERFORMANCE.md).

## Kept from E

The order of sections (place, frequency, name, mode, last heard, messages), the Sent list's status words, the
existing translation keys, the hint bar and the status strip.

## New in E.3

The signal meter, the technical mode row, the status row for the host link, the clock from a GPS fix, the station's
average, and E.3 remaining on screen while receiving FM and while transmitting.
