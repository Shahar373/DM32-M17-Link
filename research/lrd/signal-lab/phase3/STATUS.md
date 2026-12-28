<!-- SPDX-License-Identifier: MIT -->
# Status of phase 3

2026-12-28. **The C receiver works and fits, on paper and on a computer. It has never run on a radio.** Nothing was flashed, transmitted or connected. Production firmware, FP3.1's branch and shared CI are untouched.

| Part | State | Label |
|---|---|---|
| Receiver, sender, codes, text, positions, answer, transaction in fixed-point C | done | HOST |
| Against Python on the same samples | done | SIMULATION |
| K = 7 against K = 9, and FP3.1's own decoder | done | SIMULATION, BUILD |
| **Preferred candidate: K = 9 in 3,188 B of its own (`k9-tight`)**, HD DATA's memory untouched | built, compared with the larger one on the same samples | SIMULATION, BUILD |
| At 1 Hz fading within 0.5 dB of Python | **not shown**: [part 8](docs/REVIEW_QUESTIONS.md#8-slow-fading-why-c-lies-behind-python) | SIMULATION |
| Processor with HD DATA and LRD at once | **open**, may pass S7's 30 % | ESTIMATE |
| Letting go of other people's bursts early | proposal only: [EARLY_REJECTION](docs/EARLY_REJECTION.md) | – |
| Compiled with the firmware's compiler: sizes, stacks, a full image of the dedicated profile | done, image not flashed | BUILD |
| The compiled code run instruction by instruction: same results as on the computer | done | HOST |
| Cycles, load, deadline | from counted instructions between two bounds | **ESTIMATE** |
| Whole transactions, deadlines, fading, lost blocks, false alarms, strong signals, M17 beside it | done | SIMULATION |
| Faults of the radio | envelopes | SIMULATION |
| S1's capture format | synthetic captures only | HOST |
| Review by a second pair of eyes | ten faults and three small ones, repaired, each with a test. **`k9-tight`, the release/acquire writes in `lrd_svc.c` and the later experiments came after it** and were read by their author only | HOST |
| Laboratory as a ZIP | tried on Linux and under Wine | HOST; **never on Windows** |

Not verified: everything that needs a radio. [HARDWARE_UNCERTAINTY](docs/HARDWARE_UNCERTAINTY.md) lists it.

# Hand-off

- Branch `research/lrd-signal-lab`, no pull request (none was asked for). Everything new is in `research/lrd/signal-lab/phase3/`; phases 1 and 2 are as published.
- For FP3.1-S7: [docs/INTEGRATION_HANDOFF.md](docs/INTEGRATION_HANDOFF.md), numbers for programs in `results/resources.json`.
- **An error in phase 2's published pages, left as it is there:** the column "95 % range" of the table "Whole messages through a detector that stops" holds the 5th to the 95th percentile, a 90 % interval. The figures are right, the heading is not. Phase 3 had the same wrong heading; it is corrected.
- For S1: the first question is still whether the phase survives the detector (step A7).
- Tests: `./run.sh test` here; phase 1 170 and phase 2 113 passed at the last run of phase 3's first part; nothing outside `phase3/` changed since, phase 2's tables are unchanged. (Phase 2's `./run.sh test` runs 81 of its 113: `tests/test_review.py` is missing from its list. It was run by itself; phase 2's files stay as published.)
- Contracts changed: none. Hot files touched: none.
- Next step, not this session's: the owner decides on S1's receive-only laboratory image for one named radio.
