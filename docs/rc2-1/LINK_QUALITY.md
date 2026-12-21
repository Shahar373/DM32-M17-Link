<!-- SPDX-License-Identifier: MIT -->
# RC2.1 Link Quality per station

## Sources (no new on-air protocol)

| Section | Rows | Source |
|---|---|---|
| Measured here | Signal (last), Average, Bits corrected (%), Lost (% and counts), Packets, Transmissions | local LQ cache `m17l_lq` (last transmission, halving averages) |
| Messages sent | Delivered/sent, Waiting/unknown/failed, Retries, Receipt after (last and average) | messenger sent list and reliable counters |
| Reported by the station | Battery, position, status | the station's own report packets, when they exist |
| Remote reception | "not in the protocol" (dimmed) | none: M17 has no remote signal report |

A value that was never measured shows UNKNOWN or "none". RSSI, SNR, BER, distance and position are never
estimated or filled in. Distance is not shown because it needs both positions; positions are on the Location screen.

## Memory

The list has at most 12 stations (heard first, then reported, then sent to), deduplicated by callsign. The list and the
station page live in the shared UI text buffer (480 B, `_Static_assert` on the overlay), so they add no RAM of their own.
Nothing is written to flash.

## Tests

`run-m17l-rc21`: the list, a station page with and without a signal, sent-to-only peers, the remote-reception row
(SIMULATION). The Hebrew rendering is in `screens/native/08b_link_quality_station_he.png`.
