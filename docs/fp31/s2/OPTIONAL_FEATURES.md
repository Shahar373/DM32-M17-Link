<!-- SPDX-License-Identifier: MIT -->
# Studio and the parts other sessions own

Reviewed: S1 `68babbfc`, S6 `b127bc80`, S4 `8dfc806`. Studio contains no updater and no RF engine.
`m17link_studio/manager/features.py` reports a state per feature and opens the owner's own screens.

| Feature | Owner | Opened as | Connected when |
|---|---|---|---|
| firmware update, version history, recovery | S1 | its window (`python -m m17link_updater gui`, source checkout only) or the gateway's `/update` | the gateway lists module `update` |
| mapping | gateway | `/map` | the gateway answers |
| RF lab, experiment reports | S6 | `/lab` | the gateway lists module `lab` |

States: unavailable, installed, simulated, connected, unknown. The gateway is asked only when the person presses the
test button, without a token; a gateway that wants a login gives `unknown`. In a demonstration the updater is never
started. Device configuration itself is `simulated` in a demonstration (the banner says so).

Before a firmware update, a configuration backup from Studio is what **Studio holds**, not what is on the radio
(no read protocol); the updater keeps its own flash backup. The packaged Studio does not contain the updater.
