<!-- SPDX-License-Identifier: MIT -->
# Request 001, S7 to S6: three tests race with the gateway's answer

`sdr/tests/offline_integration/test_gateway_round6.py` and `test_gateway_vgw_real.py` fail now and then. **Class: intermittent, already in the baseline, a defect of the tests.** Not a regression.

The spy notes the answer (ack) when its transmission **starts**. The test then sends the second copy at once. If the first answer is still on its way, `AckResponder` joins the
two by design (`coalesced`), and the second answer that the test waits for never comes.

| Evidence (HOST, SIMULATION) | Result |
|---|---|
| CI on `29f77959`, job `gateway-integration` | 1 failed, 70 passed; hidden by `continue-on-error`. The job used the gateway of `develop`, so S4's merge was not in it |
| `02a594bc`, before S4's merge, under load | 5 of 120 and 2 of 110 fail |
| Transmission made 60 ms longer | fails every time |
| With [the patch](001-s6-ack-race.patch), 60 ms longer | passes |
| With the patch, 120 runs under the same load | 0 fail |

The patch waits until the gateway has **counted the answer as sent**. No longer wait, no repeat, no weaker assertion. Please apply it with `git apply`. After it is merged, S7 removes `continue-on-error`.
