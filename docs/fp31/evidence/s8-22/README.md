<!-- SPDX-License-Identifier: MIT -->
# S8-22: the location switches, before and after

`before.txt`: S7's joint test (branch `validation/fp31-location-joint`, `3d0b7c6c`) on S4 `957e4b1c`, where the four switches exist and nothing obeys them. 2384 answers from every GET route in all 16 combinations; 360 are wrong. SIMULATION, synthetic coordinates.

The test comes into `gateway/tests/integration/` together with S4's and S6's parts, and must pass there unedited, or with a change that is explained here.

Home Station: [`test_hs_location_policy.py`](../../../../tests/home_station/test_hs_location_policy.py), 30 tests. HD DATA store: [`test_hd_location_policy.py`](../../../../tests/hddata/test_hd_location_policy.py), 3 tests.

## A long run finds what the route test does not

[`tools/fp31/location_run.py`](../../../../tools/fp31/location_run.py), 3 minutes on S4's `ca226cec` (SIMULATION, S6's half not there): 32 phases, all 16 combinations, 5 kills. Views, event stream and files follow the switches; the ten points of "before the upgrade" are unchanged.

- **S7-6** (S7, found here, fixed): with display off, `withhold()` answered null for the switch `export_coordinates`, because of its name. Held by `tests/fp31/test_location_policy.py`.
- GPX and GeoJSON with the export switch **on** are refused when the page does not add `include_positions`, and the pages do not add it. With S4.
- With storing off the points still go to disk: S6's half, expected at this point. The run reports it in all 16 phases with storing off.
