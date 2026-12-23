<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 full (radio side)

- **Branch:** `integration/fp3-full-duplex-features`, from the receive-only checkpoint `36e44c3`. No PR, by the owner's instruction. Start at [FULL.md](../fp3/FULL.md).
- **Done:** HD LIVE, HD DATA and DATA ONLY in both directions, raw frames for a computer, Hebrew and English menus, in `m17link-fp3-full` (HOST, SIMULATION, BUILD).
- **Not done:** anything on a radio. The complete list is in [FULL.md](../fp3/FULL.md#not-complete).
- **Contracts changed:** [HOST_CONTRACT](../fp3/HOST_CONTRACT.md) revision 2: KISS capability bit 17, HDRAW STATUS, reasons 8–12. HDRAW stays version 1, and the receive-only image works as before.
- **Requests for others.** Gateway: `gateway/tests/browser/hddata.mjs:63` counts three delivered transfers for Opus even where IMBE is skipped, so the job is red without IMBE; take `radio_tx` from the operator's setting. QA: `tests/fp3/radio.py` with `two.py`
  runs two complete radios and may be reused. Kit: take the SHA-256 from a build of the commit the owner approves. RadioFoundry: port 3, bits 16 and 17. Owner: IMBE licence review.
- **Hot files touched:** `STATUS.md`, `CHANGELOG.md`, `docs/INDEX.md`, `firmware/scripts/build_profiles.sh`, `firmware/stack_floors.json`, `.github/workflows/ci.yml`.
- **Hardware checks before anything counts as validated:** [TWO_RADIO_PLAN](../fp3/TWO_RADIO_PLAN.md), each transmit stage with its own approval.
- **Next step:** the owner reviews the branch, then stage 1 with one radio and TX inhibit on.
