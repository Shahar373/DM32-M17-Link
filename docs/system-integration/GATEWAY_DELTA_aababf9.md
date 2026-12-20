# Delta check for the Gateway owner: 2a11a95 -> aababf9

The real delta is 8 files (budget-clock tests, a G-5c witness script, frontend prefs, docs). Re-run on composite `2230e09` (develop `648535d` + aababf9 + #62 + #63), SIMULATION/HOST:

- G-5b original strict witness, G-5c stage tests, GPS single-station history, #55/#56/#59/#63 tests: 35 passed, 1 xfailed (the documented residual G-5d, kept).
- GET_DEVICE 69/74/93 tests: 6 passed. `test_tx_budget_clock.py`: 3 passed. 120 TX/hour budget unchanged.

No regression found. Hardware: not verified. Not run: full suite, endurance (not requested).
