<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 full (radio side)

- **Branch:** `integration/fp3-full-duplex-features`, from the receive-only checkpoint `36e44c3`. No PR, by the owner's instruction. Start at [FULL.md](../fp3/FULL.md).
- **Done:** HD LIVE, HD DATA and DATA ONLY in both directions, raw frames for a computer, HD LIVE as IMBE frames over the serial cable, the review's firmware findings ([table](../fp3/FULL.md#findings-of-the-independent-review)), the M17 repeat policy, Hebrew and English menus, in `m17link-fp3-full` (HOST, SIMULATION, BUILD).
- **Not done:** anything on a radio. The complete list is in [FULL.md](../fp3/FULL.md#not-complete).
- **Contracts changed:** [HOST_CONTRACT](../fp3/HOST_CONTRACT.md) revision 4: HDRAW operations 10–15 and A0–A5, RX_ENABLE 2, capability bits 17, 18 and 19, reasons 8–16. **A GET_STATUS with the next number right before everything a computer sends**, packets counted on air, status bit 0x40. HDRAW stays version 1, and the receive-only image works as before.
  HD LIVE over the cable goes one direction at a time ([why](../fp3/HD_VOICE_SERIAL.md)).
- **Preflight:** `--rf-locked` for receive-only images; `tools/fp3/clean_build.sh` is the whole build gate.
- **Requests for others.** Gateway: revision 4 is taken over in its `af5a325` (tested together here); `gateway/tests/browser/hddata.mjs:63` counts three delivered transfers for Opus even where IMBE is skipped, so the job is red without IMBE; take `radio_tx` from the operator's setting. QA: `tests/fp3/radio.py` with `two.py`
  runs two complete radios and may be reused; its transmit harness asks for the status since revision 4. Kit: ST-04, ST-05; use `--rf-locked` for the receive-only image; take the SHA-256 from a build of the commit the owner approves. RadioFoundry: port 3, bits 16 to 19. Owner: IMBE licence review; whether FP2.1 gets the same repairs ([K13](../fp3/RISKS.md)); the modem SRAM measurement ([step 1.5](../fp3/TWO_RADIO_PLAN.md#step-15-is-the-modem-sram-left-alone), ST-02).
- **Hot files touched:** `STATUS.md`, `CHANGELOG.md`, `docs/INDEX.md`, `firmware/scripts/build_profiles.sh`, `firmware/stack_floors.json`, `.github/workflows/ci.yml`.
- **Hardware checks before anything counts as validated:** [TWO_RADIO_PLAN](../fp3/TWO_RADIO_PLAN.md), each transmit stage with its own approval.
- **Candidate:** firmware commit `0ba656008e9afa424c0648b2565cc780dcfacdc4`; image hashes and checks in [FULL.md](../fp3/FULL.md#build).
- **Next step:** the owner reviews the branch, then stage 1 with one radio and TX inhibit on.
