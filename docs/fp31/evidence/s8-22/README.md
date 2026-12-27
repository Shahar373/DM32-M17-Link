<!-- SPDX-License-Identifier: MIT -->
# S8-22: the location switches, before and after

`before.txt`: S7's joint test (branch `validation/fp31-location-joint`, `3d0b7c6c`) on S4 `957e4b1c`, where the four switches exist and nothing obeys them. 2384 answers from every GET route in all 16 combinations; 360 are wrong. SIMULATION, synthetic coordinates.

The test comes into `gateway/tests/integration/` together with S4's and S6's parts, and must pass there unedited, or with a change that is explained here.

Home Station: [`test_hs_location_policy.py`](../../../../tests/home_station/test_hs_location_policy.py), 30 tests. HD DATA store: [`test_hd_location_policy.py`](../../../../tests/hddata/test_hd_location_policy.py), 3 tests.

## After

SIMULATION, on the tree with all parts.

- **Joint test**, [`test_fp31_s7_location_policy.py`](../../../../gateway/tests/integration/test_fp31_s7_location_policy.py): no wrong answer in any of the 16 combinations. It came in unedited and passed; then it was made **stricter**: every export is asked for twice, with and without `include_positions=true`, a table nobody asked to hold coordinates must have none, and one that leaves them out must say how many.
- **On disk**: with storing off, no file of the gateway's folder holds the coordinate, as text or as a number, the database's log included; the same search finds it with storing on.
- **Session 8's `test_r_consent`**, unchanged: `r_consent_after.txt`. Before: a row stored, and the coordinate in CSV, GPX, telemetry and positions. Now: no row, CSV without, GPX refused; `/positions` shows the live position, which is what the first switch, on by default, means.
- **A database that candidate 2 wrote itself**, [`upgrade_from_candidate_2.py`](upgrade_from_candidate_2.py), result `upgrade.txt`: the same points after the first start, after all combinations, after retention that would remove them by age, after a restart; candidate 2 opens it again.
- **Tests that needed the old default** switch storing on by name in their set-up. No assertion was removed. The list is in the commit.

## What the browser and system tests found on the way

- `tests/system_integration` skips 199 of its 209 tests without `SI_TREE`. Run with it, six scenarios failed, all because they count stored positions; they switch storing on by name now. The first local round without it said "10 passed": not a pass of this suite.
- The screen sweep of the control centre stopped twice in a page that never filled. Cause, measured: 429, the gateway's limit of 600 requests a minute. The same count at `bbfaff93`: 622 requests, seven 429, and it passed by luck; the switches had added two dozen. The page asks once now, the sweep stays below the limit by its own count, and a 429 fails it by name. The limit is unchanged.

## A long run finds what the route test does not

[`tools/fp31/location_run.py`](../../../../tools/fp31/location_run.py), 3 minutes on S4's `ca226cec` (SIMULATION, S6's half not there): 32 phases, all 16 combinations, 5 kills. Views, event stream and files follow the switches; the ten points of "before the upgrade" are unchanged.

- **S7-6** (S7, found here, fixed): with display off, `withhold()` answered null for the switch `export_coordinates`, because of its name. Held by `tests/fp31/test_location_policy.py`.
- GPX and GeoJSON with the export switch **on** are refused when the page does not add `include_positions`, and the pages do not add it. With S4.
- With storing off the points still went to disk: S6's half was not there. Now `location_run.txt`: nothing wrong in 3 minutes.
