<!-- SPDX-License-Identifier: MIT -->
# Two constants for slow fading: not adopted

Phase 3's receiver lies 0.7 dB behind the Python model at 1 Hz fading (0.0 to 1.4). Two changed constants win back a part of it: the receiver then holds on longer to a signal that has faded. **The reference stays phase 3's receiver. The recommendation is to leave it so.** All SIMULATION.

| | Accepted receiver | With two constants |
|---|---:|---:|
| Threshold of a burst at 1 Hz, 300 paired bursts | 27.0 dB-Hz | 26.7 (**0.28 dB better**, 0.11 to 0.48) |
| steady, 10 Hz, 36 Hz | | 0.01, 0.04, 0.02 dB better: nothing |
| Whole transactions at 1 Hz, four kinds | 26.6 to 27.0 | 26.2 to 26.7, 0.1 to 0.4 dB better, ranges overlap |
| **Busy after a burst breaks off, median** | 1.8 s, 1.7 s, 3.7 s | **4.0 s, 3.9 s, 6.0 s** |
| … nine of ten free again after | 2.4, 2.3, 4.4 s | 4.8, 4.9, 6.8 s |
| Busy on noise | 0.16 % of the time | 0.34 % |
| Confirmed messages that were wrong | 0 | 0 |

The three figures in a cell are for 22, 30 and 50 dB-Hz, 150 bursts each. The extra occupancy is 2.2 to 2.3 s on average.

## What the extra time costs

Somebody's burst breaks off, and a message for this radio begins shortly after. How often is it read? 60 runs each.

| It begins after | 24 dB-Hz: accepted | two constants | 30 dB-Hz: accepted | two constants | 50 dB-Hz: accepted | two constants |
|---:|---:|---:|---:|---:|---:|---:|
| 1 s | 22 % | 0 % | 20 % | 0 % | 2 % | 0 % |
| 2 s | 72 % | 2 % | 70 % | 2 % | 3 % | 0 % |
| 3 s | 87 % | 13 % | 90 % | 15 % | 18 % | 5 % |
| 4 s | 75 % | 52 % | 87 % | 52 % | 72 % | 3 % |
| 6 s | 85 % | 85 % | 93 % | 93 % | 90 % | 52 % |
| 8 s | 85 % | 85 % | 88 % | 88 % | 80 % | 80 % |

In no run did the two constants read a message that the accepted receiver missed.

**Why not:** 0.3 dB on one kind of channel against two more deaf seconds after every broken burst. Bursts break off on purpose too, when a sender yields to a PTT. If slow fading turns out to matter on real recordings, the better road is a receiver that lets go of a dead burst by a different rule. That would be new work.

Sources: `results/two_fades.csv`, `two_cut.csv`, `two_behind.csv`, `two_traffic.csv`, `transactions_free_two_constants_1hz.csv`.
