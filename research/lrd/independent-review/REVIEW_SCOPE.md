# Review scope

Session LRD-S3, independent review of the long range data research. **HOST and SYNTHETIC work only: no radio, no SDR, no transmission, no flashing. Nothing in this folder is a measurement.**

## What was audited

| | Branch | Commit |
|---|---|---|
| Base | `integration/field-preview-3.1` | `8daa4ddb5f11aec2df8e5ce5aa0d7b622db7b9f8` |
| Authors' baseline | | `63b778430b5f973439c99ead19f364fd7c6b3b62` |
| S1, hardware | `research/lrd-hardware-phy` | `dd8d7de12448d2567f8f840e7c2c1bd8887952f3` |
| S2, signal lab | `research/lrd-signal-lab` | `493fc9fbe1342775b853105449c04e4c92858271` |
| Reference, adaptive link | `research/fp31-adaptive-link` | `da3c59d9d2179edde82d4de3aa16fb86934d3a16` |
| Upstream firmware, pinned by the project | RadioFoundry | `56417e3ea1660122d5911e94bd4f761efbc46b74` |
| **Separate annexes**, pushed while this review ran: S1 phase 2 | `research/lrd-hardware-phy` | `06f0e5a26d5e1c324238290da89670a16bc6daa5`, documents of `3accdc3b9ddf9dd413f2d864cfa3db5a7ec9dc2d` |
| S2 phase 2 | `research/lrd-signal-lab` | `db4fbde4563f876fdbf921d035b0d9717839ea3a` |

The pinned commits were exported with `git archive` and read there; no research branch was changed. The base branch also moved (to `b02e0c5`) during the review; that is FP3.1 work and was not reviewed.
The findings are about the pinned commits; what phase 2 changes is in the annexes of [S1_S2_RECONCILIATION.md](S1_S2_RECONCILIATION.md).

**Extension, 2026-12-29:**

| | Branch | Commit |
|---|---|---|
| S2 phase 3 | `research/lrd-signal-lab` | `1ee6e93b6c0e340a1a68539bfe557910f52bbf72` |
| S1 phase 3 | `research/lrd-hardware-phy` | `5c93e880` |
| FP3.1 Candidate 4 | `integration/field-preview-3.1` | `83e6afc93886c21ca086c97ae0d1b973089e3027` |

## How

1. Expectations written down before opening the reports and committed first (`8410dd3`): [PRIOR_EXPECTATIONS.md](PRIOR_EXPECTATIONS.md).
2. Own tools that import nothing from S1 or S2: bounds, a receive-path simulator with many detector models, an FP3.1 link.
3. S2's unmodified code driven with fresh seeds, and under conditions it had not been run under.
4. Both authors' test suites: S1 7 passed, 4 skipped (firmware tree not present); S2 170 passed; S1 phase 2 76 passed, 6 skipped (they need the C-SKY toolchain and tree).
5. The upstream documents and drivers read for every hardware statement the conclusions rest on.

## Documents

| | |
|---|---|
| [DECISION.md](DECISION.md) | the decisions and the figures that may be quoted |
| **[PHASE3_REVIEW.md](PHASE3_REVIEW.md)** | **the review of phase 3, question by question** |
| [FINDINGS.md](FINDINGS.md) | all findings, by severity; phase 3 at the end |
| [EVIDENCE_MATRIX.md](EVIDENCE_MATRIX.md) | every primary claim and its class |
| [NUMERICAL_AUDIT.md](NUMERICAL_AUDIT.md), [STATISTICAL_REVIEW.md](STATISTICAL_REVIEW.md) | units, bounds, reproduction, intervals |
| [PHYSICAL_MODEL_AUDIT.md](PHYSICAL_MODEL_AUDIT.md) | what must be true inside the receiver chip |
| [RECEIVER_FAIRNESS.md](RECEIVER_FAIRNESS.md) | blind reception, the whole exchange, the comparison with FP3.1, message and position formats |
| [EMBEDDED_REVIEW.md](EMBEDDED_REVIEW.md) | memory, processor, transmit path |
| [S1_S2_RECONCILIATION.md](S1_S2_RECONCILIATION.md) | where the two agree, and how independent that is; annex on S1 phase 2 |
| [VALIDATION_PLAN.md](VALIDATION_PLAN.md) | the smallest measurements that decide |
| [INDEPENDENT_EXPERIMENTS.md](INDEPENDENT_EXPERIMENTS.md) | every script, its seeds, its result, how to run it |
| [HANDOFF.md](HANDOFF.md) | session hand-off |
| [GATE_REVIEW.md](GATE_REVIEW.md) | comments on the gates S7 proposed |

## Not done

(First review. Phase 3 has since been built with the C-SKY toolchain and fading was repeated; what is missing there is in PHASE3_REVIEW.md.)

* No C-SKY build: memory, stack and cycles are source reading and arithmetic.
* Fading was not reproduced; S2's fading figures are quoted as theirs.
* S2's whole parameter study (about 16,000 exchanges) was not repeated; its headline points were, with 80 to 180 new runs each.
* The real detector inside the FD6818 is not documented anywhere we could find. No simulation here or there says what it is.
