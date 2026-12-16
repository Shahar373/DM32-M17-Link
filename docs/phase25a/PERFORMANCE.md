<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: performance (D vs E vs E.3)

**HOST + SIMULATION.** The UI code compiled for this computer and driven by uiSim with synthetic data. Draw times are
host CPU times (x86-64): only the ratio between designs is meaningful. Nothing was timed on the radio.
Command: `tools/home-e3/measure.sh` (`tools/home-e3/bench_main.c` replaces uiSim's `main`). Raw data:
[data/perf.tsv](data/perf.tsv).

## Method

For each design and scenario the benchmark runs the setup script, then:

1. calls `ui_app_draw()` 2000 times and reports the mean (a full home draw into the frame buffer);
2. copies the frame buffer, advances the simulator 100 ms with nothing changed, and counts rows that differ
   (**idle tick rows**: what a partial update would send when nothing happens);
3. changes one input (RSSI step, or a message arriving), advances 100 ms and counts changed rows (**change rows**).

The display driver (`gfx.c`) already hashes each row and sends only changed bands to the panel, so changed rows
approximate the transfer work.

## Results

| Scenario | Change | Draw µs (host) D / E / E.3 | Idle tick rows D / E / E.3 | Change rows D / E / E.3 |
|---|---|---|---|---|
| M17 idle | RSSI -101 → -95 dBm | 153 / 142 / 163 | 0 / 0 / 0 | 18 / 16 / 28 |
| M17 receiving | RSSI → -80 dBm | 145 / 141 / 186 | 0 / 0 / 0 | 11 / 11 / 31 |
| FM receiving | RSSI → -70 dBm | 153 / 148 / 161 | 0 / 0 / 0 | 14 / 14 / 20 |
| Message arrives | new inbox message | 153 / 144 / 162 | 0 / 0 / 0 | 88 / 88 / 52 |

(One run of 2000 draws each. A second run differed by up to about 10 %.)

## Reading the numbers

- **No idle redraw work.** With nothing changing, no row changes in any design: E.3 has no animation, blinking or
  clock in seconds.
- **Signal changes cost more rows in E.3** (20 to 31 rows instead of 11 to 18): the number, the bar and the
  "Receiving" word change, while D and E show less signal detail on the home. 31 rows is about 10 % of the panel.
- **Message arrival costs fewer rows in E.3** (52 vs 88): RadioFoundry's toast covers the bottom in all designs, and
  E.3's message section changes in place.
- **Draw time** is about 5 to 30 % above D and E on the host: more text and 20 segments. The full draw stays far
  below one display frame on the host; on the radio it is NOT VERIFIED (K-09).
- **Hysteresis** keeps a reading that wanders ±1 dB at a segment edge from redrawing the bar
  ([SIGNAL_METER.md](SIGNAL_METER.md)); only the number changes.

## Partial updates

E.3 draws the whole home into the frame buffer, like D and E and every RadioFoundry screen. The partial update is
the display driver's row hashing, which works unchanged. No new update path was added.

## Allocations

None. No heap, no timers, no task. One static byte. See [MEMORY_REPORT.md](MEMORY_REPORT.md).
