<!-- SPDX-License-Identifier: MIT -->
# Request to Session 7: the intermittent `test_a_lost_final_report_is_asked_for`

- **File:** `gateway/tests/integration/test_api_hddata_trx.py` (S4-owned).
- **Seen:** Phase 0 baseline, failed once in a parallel run and passed 3 of 3 alone (TEST_MATRIX.md). The cause was not investigated.
- **This session:** it did not fail in any full `-n 4` run on `feature/fp31-gateway-operations`. That is not evidence that it is fixed.
  Nothing in the test or in the code it covers was changed to make it pass.
- **Wanted from S7:** when CI or the integration run shows it failing, keep the log (the transfer's state and the dropped frames)
  and hand it to S4. Please do not mark it skipped, rerun-on-failure or with a longer limit without a cause.
