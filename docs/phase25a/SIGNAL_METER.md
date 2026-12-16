<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: the E.3 signal meter

A **relative RSSI meter**: the receiver's RSSI reading in dBm, drawn on a fixed scale. It is not calibrated in
S-units and is never labeled with S-units.

## Scale

| Item | Value | Why |
|---|---|---|
| Range | -120 to -60 dBm | The same range as RadioFoundry's FM receive meter (`draw_meter` in `ui_screens.c`), so both meters agree |
| Segments | 20 of 3 dB | `E3M_SEGS`, `E3M_STEP_DB` |
| Lit segments | 0 at or below -120 dBm; at least 1 above -120; `(dBm + 120) / 3`, capped at 20 | `e3m_raw()` |
| Scale labels | -120, -100, -80, -60 under ticks | The bar's own unit; no S-unit |
| Number | The reading in whole dBm, at the right of the label row | Never smoothed: the number is the reading |

## States

`e3m_state(dbm, rx, tx, asleep)` decides, in this order:

| State | When | Bar | Words (not color alone) |
|---|---|---|---|
| TX | radio transmitting | outlines only | "TX" in red, elapsed `m:ss` in red; under the bar "2:57 left of 3:00" (time-out timer) |
| Asleep | `rx_sleeping` (battery save has the receiver off) | outlines only | "Power saving", "-- dBm" |
| None | `rssi_dbm == 0` (no reading) | outlines only | "-- dBm" |
| Quiet | a reading, squelch closed | gray segments | "-101 dBm" |
| Signal | a reading, receiving | green segments | "Receiving", "-78 dBm" |

TX shows no RSSI and no power: the radio does not measure its transmit power, so none is shown
(brief: "Do not display estimated transmission power as a measured quantity").

## No flicker

`e3m_level(dbm, prev)` adds 1 dB of hysteresis at each segment edge:

- one more segment only when the reading reaches the next edge **plus 1 dB**;
- one fewer only when it falls below the current edge **minus 1 dB**;
- a change of two segments or more is shown at once (a real change, not noise);
- no previous value (first draw, or after "no reading"): the raw level.

A reading that wanders ±1 dB around an edge therefore keeps the same segment count. The number still shows the reading.
Memory: one `int8_t` (`meter_prev`). No history, no averaging buffer.

## Tested (HOST)

`tests/home-e3/test_e3_meter.c`, 3868 checks, 0 failed:

- state priority (TX over asleep over no reading);
- raw level at every dBm from -140 to 0 (bounds, monotonic, 1 above -120, 20 at the top);
- hysteresis: a reading wobbling between -90 and -91 dBm (the 9/10 edge) never changes the count; one more segment
  at -89, one fewer only at -92;
- from every previous count (-1 to 20) and every reading from -130 to -50 dBm the result stays within 0..20 and at
  most one segment from the raw level;
- jumps of several segments are immediate (-70 dBm from 9 gives 16; -110 dBm from 16 gives 3);
- a corrupt previous count is ignored.

Simulator checks ([TEST_RESULTS.md](TEST_RESULTS.md)): "-101" idle, "Receiving" in a stream, "TX" and no "dBm" while
transmitting, "-- dBm" with no reading, "Power saving" while asleep.

## What it is not

| Not shown | Why |
|---|---|
| S-units | No calibration exists for this receiver |
| Signal quality, BER, SNR | Not measured by the radio |
| Distance | Cannot be derived from RSSI |
| The remote station's signal | The meter is the signal here, now. The station's history is in "Last heard" as "Average from CALL", a separate section. |
| A stale reading as fresh | With the receiver asleep the meter says "Power saving" and shows no number. The view has no reading timestamp, see [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) IR-25A-02. |
