<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 HD integration laboratory

- **Branch:** `integration/fp3-hd-lab`, from `integration/field-preview-2.1` @ `7261563`. No PR, by the owner's instruction. Start at [HD_LAB.md](../fp3/HD_LAB.md).
- **Done:** modem fix, FP3 resources, HD LIVE and HD DATA in one receive-only image with the transmitter locked (BUILD, SIMULATION); Gateway page, Studio tab, SDR reception, firmware to computer
  end to end (HOST, SIMULATION, SYNTHETIC). Evidence: [acceptance](../fp3/ACCEPTANCE.md), [tests](../fp3/TEST_REPORT.md), [resources](../fp3/RESOURCES.md).
- **Not done:** anything on a radio; transmission; stored voice on the handheld; the conformance job (its submodule was not fetched); Windows and Raspberry Pi jobs; GitHub's CI.
- **Tests run:** listed with results in the test report.
- **Contracts changed:** KISS port 3 (HDRAW v1) and capability bit 16, only in the laboratory image. Everything earlier is unchanged; port 3 is still a protocol violation in other images.
- **Requests for others:** RadioFoundry: allocate or refuse port 3 and bit 16. Owner: IMBE licence review.
- **Hot files touched:** `STATUS.md`, `CHANGELOG.md`, `firmware/scripts/build_profiles.sh`, `firmware/stack_floors.json`, `.github/workflows/ci.yml`, `docs/INDEX.md`.
- **Hardware checks before anything counts as validated:** [the plan](../fp3/HARDWARE_PLAN.md), first A2 (lock, dummy load), A4 (times), A6 (modem SRAM), then C1 and C2.
- **Next step:** the owner reviews the branch and the plan. Then stage A with one radio, supervised.
