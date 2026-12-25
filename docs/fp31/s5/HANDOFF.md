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

## Phase B, 2026-12-24

- Done (SIMULATION and HOST, no person has listened): Audio Lab with an owner pilot and the formal word-test tools; review of the objective; robust data with blind acquisition; recognition under difficult conditions;
  advisor and text/position fallback, each alone; a framework that takes measured quality curves. Start at [PHASE_B.md](../../../research/fp31-adaptive-link/docs/PHASE_B.md).
- Decision proposed: automatic codec switching stays **no**. Fallback to text and position as an **offer**, never automatic, driven by the peer's report. HD stays the default. Recognition needs the tighter opening limit.
- Corrected: Phase A's recognition result does not hold for two-level signals without that limit; Phase A's objective could not have decided for quality.
- Not done: any human listening, a corpus of words (needs people), fixed point and DM32 time for the acquisition, any cable or air test, patent and table licences.
- Contracts: none changed. For C10: `voice` and `data` states as they are would carry service D; "nothing confirmed" is `data: unconfirmed`, not `lost`.
- Requests: owner, the 10 to 15 minute pilot (`audiolab/START_AUDIO_LAB.bat`). Coordinator, ten listeners and four speakers if the pilot is encouraging.
- Tests: `python -m pytest -q research/fp31-adaptive-link/tests`; workflows `fp31-s5-adaptive` and `fp31-s5-audiolab`.

## Paused, 2026-12-25

Phase B was accepted. Work is paused until the owner's listening results. Optional merge as isolated research: [S7_HANDOFF.md](S7_HANDOFF.md).
