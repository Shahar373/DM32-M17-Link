<!-- SPDX-License-Identifier: MIT -->
# S8-22: the location switches, before and after

`before.txt`: S7's joint test (branch `validation/fp31-location-joint`, `3d0b7c6c`) on S4 `957e4b1c`, where the four switches exist and nothing obeys them. 2384 answers from every GET route in all 16 combinations; 360 are wrong. SIMULATION, synthetic coordinates.

The test comes into `gateway/tests/integration/` together with S4's and S6's parts, and must pass there unedited, or with a change that is explained here.

Home Station: [`test_hs_location_policy.py`](../../../../tests/home_station/test_hs_location_policy.py), 30 tests. HD DATA store: [`test_hd_location_policy.py`](../../../../tests/hddata/test_hd_location_policy.py), 3 tests.
