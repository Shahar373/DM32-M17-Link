<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 5, adaptive link research

- Branch: `research/fp31-adaptive-link`, from `d3c3c1765c9409cd538b83d01c34d2c4c1d8a334`. No PR: none was asked for.
- Done (SIMULATION and HOST): format thresholds through the FP3 modem code; mode recognition; three controller architectures, five fixed modes and an oracle in 25 scenarios; robust text and position;
  C code, golden vectors, tests; field and listening protocols. Start at [the README](../../../research/fp31-adaptive-link/README.md).
- Decision proposed: **no automatic adaptation**. Manual long-range voice with automatic recognition, advice from the peer's report, robust position and text.
- Not done: any DM32 timing, any over-the-air or cable test, any human listening; the hand-over from voice to text as a policy; MBE 2400's overlap with the IMBE code; its licence.
- Tests: `python -m pytest -q research/fp31-adaptive-link/tests`. 33 pass with the modem probe, 28 pass and 5 skip without a prepared firmware tree.
- Contracts changed: none. `auto` (C10) should stay reserved. A long-range voice mode would need a new name there.
- Requests: S3, measure how much of MBE 2400 is already in the dedicated profile. Owner: licence question, word test.
- Hot files touched: none. One new workflow, `.github/workflows/fp31-s5-adaptive.yml`.
- Hardware checks needed: [plan](../../../research/fp31-adaptive-link/docs/HARDWARE_PLAN.md), steps 0 to 9.
